import type { DeliveryKitBuildResult, DeliveryKitPreview } from './deliveryKit'
import { notifyBackendAuthMismatch, notifyBackendUnreachable } from './backendConnection'

const API_BASE = import.meta.env.DEV ? (import.meta.env.VITE_API_BASE ?? '') : ''

export type HealthResponse = {
  status: string
  phase?: number
  ffprobe_available: boolean
  user_data_root: string
  app?: string
  app_version?: string
  instance_id?: string
  auth_required?: boolean
}

export type BackendEndpoint = {
  base: string
  token: string | null
}

export type RecentShow = {
  path: string
  show_name: string
  last_used: string
  dashboard_view: string | null
}

export type ShowSummary = {
  path: string
  show_name: string
  preset: string | null
  schema_version: number | null
  config_notes?: string[]
}

export type DashboardViewMode = 'cards' | 'compact'

export type ParsedFile = {
  screen_prefix: string
  slug: string
  version: number
  date: string
  extension: string
  is_loop: boolean
  original_name: string
  show_token?: string | null
  artist_initials?: string | null
}

export type MediaFile = {
  filename: string
  size_bytes: number
}

export type ScreenFileDetail = {
  filename: string
  file_path: string
  size_bytes: number
  location: string
  specs: {
    width: number | null
    height: number | null
    framerate: number | null
    codec: string | null
    media_kind?: string
    frame_count?: number | null
    probe_succeeded: boolean
  }
  spec_status: {
    resolution: SpecStatus
    codec: SpecStatus
    fps: SpecStatus
  }
  warnings: string[]
  failures: string[]
  infos?: string[]
}

export type ScreenSnapshot = {
  screen_id: string
  screen_name: string
  resolution: string | null
  parsed_files: ParsedFile[]
  unparsed_files: string[]
  files: MediaFile[]
  file_count: number
  slug_count: number
}

export type DashboardSnapshot = {
  show_root: string
  show_name: string
  show_date: string
  screens: Record<string, ScreenSnapshot>
  special_folders: Record<string, string[]>
  review_files: string[]
  stale_folders: { name: string; path: string; file_count: number }[]
  multi_version_slugs: { label: string; versions: ParsedFile[] }[]
  last_delivery: string | null
  days_until_show: number | null
  config_notes?: string[]
}

export class ApiError extends Error {
  status: number
  code?: string

  constructor(message: string, status: number, code?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

export class BackendUnreachableError extends Error {
  constructor() {
    super("Can't reach the Show Media Intake backend.")
    this.name = 'BackendUnreachableError'
  }
}

export class BackendAuthError extends Error {
  constructor() {
    super('The app and its backend no longer match.')
    this.name = 'BackendAuthError'
  }
}

export function formatDashboardError(err: unknown): string {
  return describeApiError(err)
}

type ParsedApiError = { message: string; code?: string }

async function parseError(response: Response): Promise<ParsedApiError> {
  const text = await response.text()
  if (!text) {
    return { message: 'The backend sent an empty response.' }
  }
  try {
    const body = JSON.parse(text) as {
      detail?: string | { msg?: string; message?: string; code?: string } | { msg: string }[]
    }
    if (typeof body.detail === 'string') {
      return { message: body.detail }
    }
    if (Array.isArray(body.detail)) {
      return { message: body.detail.map((item) => item.msg).join('; ') }
    }
    if (body.detail && typeof body.detail === 'object') {
      const detail = body.detail
      return {
        message: detail.message || detail.msg || text,
        code: detail.code,
      }
    }
    return { message: text }
  } catch {
    return { message: text }
  }
}

let cachedEndpoint: BackendEndpoint | null = null

export async function resolveBackend(options?: { force?: boolean }): Promise<BackendEndpoint> {
  if (import.meta.env.DEV) {
    cachedEndpoint = { base: API_BASE, token: null }
    return cachedEndpoint
  }
  if (cachedEndpoint && !options?.force) {
    return cachedEndpoint
  }
  const { invoke } = await import('@tauri-apps/api/core')
  try {
    const config = await invoke<{ port: number; token: string }>('get_backend_config')
    cachedEndpoint = { base: `http://127.0.0.1:${config.port}`, token: config.token }
    return cachedEndpoint
  } catch (err) {
    console.debug(err)
    throw new BackendUnreachableError()
  }
}

async function apiRequest<T>(path: string, options?: RequestInit, allowRetry = true): Promise<T> {
  let endpoint: BackendEndpoint
  try {
    endpoint = await resolveBackend()
  } catch (err) {
    if (err instanceof BackendUnreachableError) {
      notifyBackendUnreachable()
    }
    throw err
  }
  const headers = new Headers(options?.headers)
  if (!headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (endpoint.token) {
    headers.set('X-SMIT-Token', endpoint.token)
  }
  let response: Response
  try {
    response = await fetch(`${endpoint.base}${path}`, { ...options, headers })
  } catch (err) {
    console.debug(err)
    if (allowRetry) {
      cachedEndpoint = null
      return apiRequest(path, options, false)
    }
    notifyBackendUnreachable()
    throw new BackendUnreachableError()
  }
  if (response.status === 401) {
    if (allowRetry) {
      cachedEndpoint = null
      return apiRequest(path, options, false)
    }
    notifyBackendAuthMismatch()
    throw new BackendAuthError()
  }
  if (response.status === 502 || response.status === 503 || response.status === 504) {
    if (allowRetry) {
      cachedEndpoint = null
      return apiRequest(path, options, false)
    }
    notifyBackendUnreachable()
    throw new BackendUnreachableError()
  }
  if (!response.ok) {
    const parsed = await parseError(response)
    throw new ApiError(parsed.message, response.status, parsed.code)
  }
  if (response.status === 204) {
    return undefined as T
  }
  return response.json() as Promise<T>
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>('/api/health')
}

export function fetchRecentShows(): Promise<RecentShow[]> {
  return apiRequest<RecentShow[]>('/api/recent-shows')
}

export function loadShow(path: string): Promise<ShowSummary> {
  return apiRequest<ShowSummary>(`/api/shows/load?path=${encodeURIComponent(path)}`)
}

export function fetchScreenFiles(
  path: string,
  screenId: string,
): Promise<{ path: string; screen_id: string; files: ScreenFileDetail[] }> {
  const params = new URLSearchParams({ path, screen_id: screenId })
  return apiRequest(`/api/shows/screen-files?${params}`)
}

export function fetchDashboard(path: string): Promise<DashboardSnapshot> {
  return apiRequest<DashboardSnapshot>(
    `/api/shows/dashboard?path=${encodeURIComponent(path)}`,
  )
}

export function patchDashboardView(
  path: string,
  view: DashboardViewMode,
): Promise<{ path: string; dashboard_view: string }> {
  return apiRequest('/api/recent-shows/dashboard-view', {
    method: 'PATCH',
    body: JSON.stringify({ path, view }),
  })
}

export function fetchDeliveryLog(path: string): Promise<{ path: string; lines: string[] }> {
  return apiRequest(`/api/shows/delivery-log?path=${encodeURIComponent(path)}`)
}

export type DeliveryHistoryEntry = {
  timestamp: string
  source_path: string
  copied: number
  review: number
  skip: number
  notes: string | null
  intake_log_path: string | null
}

export function fetchDeliveryHistory(
  path: string,
): Promise<{ path: string; entries: DeliveryHistoryEntry[] }> {
  return apiRequest(`/api/shows/delivery-history?path=${encodeURIComponent(path)}`)
}

export function fetchIntakeLogContent(
  showPath: string,
  logPath: string,
): Promise<{ log_path: string; content: string }> {
  const params = new URLSearchParams({ path: showPath, log_path: logPath })
  return apiRequest(`/api/shows/intake-log?${params.toString()}`)
}

export function migrateShow(path: string): Promise<{ backup_path: string; message: string }> {
  return apiRequest(`/api/shows/migrate?path=${encodeURIComponent(path)}`, {
    method: 'POST',
  })
}

export function createShow(
  parentPath: string,
  showName: string,
  showDate: string,
  folderName?: string,
): Promise<ShowSummary> {
  return apiRequest<ShowSummary>('/api/shows/create', {
    method: 'POST',
    body: JSON.stringify({
      parent_path: parentPath,
      show_name: showName,
      show_date: showDate,
      ...(folderName ? { folder_name: folderName } : {}),
    }),
  })
}

// --- Intake Delivery ---

export type IntakeAction =
  | 'COPY'
  | 'COPY_WITH_WARNING'
  | 'ROUTE_TO_REVIEW'
  | 'SKIP_IDENTICAL'
  | 'HOLD'

export type SpecStatus = 'default' | 'warn' | 'fail'

export type IntakeSpecs = {
  width: number | null
  height: number | null
  framerate: number | null
  codec: string | null
  codec_label?: string | null
  profile?: string | null
  pix_fmt?: string | null
  bit_depth?: number | null
  bit_depth_label?: string | null
  has_alpha?: boolean | null
  variable_frame_rate?: boolean
  avg_framerate?: number | null
  media_kind?: string
  probe_succeeded: boolean
  probe_error: string | null
}

export type IntakeFilePlan = {
  filename: string
  source_path: string
  parsed: {
    kind: 'full' | 'partial' | 'none'
    parsed?: ParsedFile
    screen_prefix?: string
    original?: string
    problems?: string[]
  }
  specs: IntakeSpecs | null
  spec_status: {
    resolution: SpecStatus
    codec: SpecStatus
    fps: SpecStatus
  }
  size_bytes: number
  frame_count?: number
  media_kind?: string
  destination_path: string
  destination_label: string
  action: IntakeAction
  warnings: string[]
  failures: string[]
  infos?: string[]
  sequence_paths?: string[]
  version_conflict: {
    existing_versions: ParsedFile[]
    incoming_version: number
  } | null
}

import type { PlanSummary, ResultSummary } from './intakeSummary'

export type IntakeStaleFolder = {
  name: string
  path: string
  file_count: number
}

export type IntakeScanResult = {
  show_path: string
  source_path: string
  intake_mode?: 'routed' | 'flat'
  scan_id: string
  plans: IntakeFilePlan[]
  stale_folders: IntakeStaleFolder[]
  /** Totals and the can-proceed rule, worked out by the backend. */
  summary?: PlanSummary
}

export type IntakeItemOutcome = {
  source: string
  destination: string
  outcome: 'copied' | 'skipped' | 'routed_to_review' | 'failed' | 'waiting'
  reason?: string | null
}

export type IntakeExecuteResult = {
  show_path: string
  source_path: string
  result: {
    copied: string[]
    skipped: string[]
    routed_to_review: string[]
    copy_failures: { source_path: string; reason: string }[]
    waiting?: string[]
    items?: IntakeItemOutcome[]
    /** File counts and bytes per outcome, worked out by the backend. */
    summary?: ResultSummary
  }
  intake_log_path: string
  detail_log_path?: string
}

export type IntakeScanProgress = {
  current: number
  total: number
  filename: string
}

export type IntakeCopyProgress = IntakeScanProgress & {
  status: 'copying' | 'done' | 'failed' | 'skipped' | 'waiting'
  bytes_copied?: number
  bytes_total?: number
  job_bytes_copied?: number
  job_bytes_total?: number
  message?: string
}

export function copyProgressPercent(progress: IntakeCopyProgress): number {
  if (progress.job_bytes_total && progress.job_bytes_total > 0) {
    const copied = progress.job_bytes_copied ?? 0
    return Math.min(100, Math.round((copied / progress.job_bytes_total) * 100))
  }
  if (progress.total > 0) {
    return Math.min(100, Math.round((progress.current / progress.total) * 100))
  }
  return 0
}

function wsOrigin(): string {
  const base = API_BASE || window.location.origin
  const url = new URL(base, window.location.origin)
  const protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${url.host}`
}

const LOST_WHILE_COPYING =
  'Connection to the backend was lost while copying. Files already finished are safe; the file in progress was not completed. Restart the app, scan the same folder again, and proceed to finish the delivery.'

const SCAN_EXPIRED_MESSAGE =
  'This scan is no longer available (the app restarted or it is over 4 hours old). Run the scan again.'

export class IntakeWebSocketError extends Error {
  code?: string
  started = false
  /** True when the server sent an error frame. That must not be run again over HTTP. */
  serverRejected = false

  constructor(
    message = 'Could not connect to intake service',
    options?: { code?: string; started?: boolean; serverRejected?: boolean },
  ) {
    super(message)
    this.name = 'IntakeWebSocketError'
    this.code = options?.code
    this.started = options?.started ?? false
    this.serverRejected = options?.serverRejected ?? false
  }
}

/** HTTP is only a fallback when the socket died before the server accepted the copy. */
export function shouldFallbackToHttp(startedSeen: boolean): boolean {
  return !startedSeen
}

function errorCode(err: unknown): string | undefined {
  if (err instanceof ApiError || err instanceof IntakeWebSocketError) {
    return err.code
  }
  return undefined
}

export function intakeErrorReturnsToFolderSelect(err: unknown): boolean {
  return errorCode(err) === 'scan_expired'
}

export function formatIntakeError(err: unknown): string {
  return describeApiError(err)
}

function websocketUrl(base: string, path: string): string {
  if (!base) {
    return `${wsOrigin()}${path}`
  }
  const url = new URL(base)
  const protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${url.host}${path}`
}

async function intakeWebSocket<TComplete>(
  path: string,
  payload: object,
  onEvent?: (data: Record<string, unknown>) => void,
): Promise<TComplete> {
  const endpoint = await resolveBackend()
  const message = {
    ...payload,
    ...(endpoint.token ? { token: endpoint.token } : {}),
  }
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(websocketUrl(endpoint.base, path))
    let settled = false
    let startedSeen = false

    const fail = (err: Error) => {
      if (settled) {
        return
      }
      settled = true
      reject(err)
      ws.close()
    }

    ws.onopen = () => {
      ws.send(JSON.stringify(message))
    }

    ws.onmessage = (event) => {
      let data: Record<string, unknown>
      try {
        data = JSON.parse(String(event.data)) as Record<string, unknown>
      } catch {
        fail(new Error('Invalid WebSocket response'))
        return
      }

      if (data.type === 'started') {
        startedSeen = true
        return
      }

      if (data.type === 'error') {
        fail(
          new IntakeWebSocketError(String(data.message ?? 'Intake operation failed'), {
            code: data.code ? String(data.code) : undefined,
            started: startedSeen,
            serverRejected: true,
          }),
        )
        return
      }

      if (data.type === 'progress') {
        onEvent?.(data)
        return
      }

      if (data.type === 'complete') {
        if (settled) {
          return
        }
        settled = true
        const result = Object.fromEntries(
          Object.entries(data).filter(([key]) => key !== 'type'),
        )
        resolve(result as TComplete)
        ws.close()
      }
    }

    ws.onerror = () => {
      const copying = path.includes('/execute/')
      fail(
        new IntakeWebSocketError(
          startedSeen && copying ? LOST_WHILE_COPYING : 'Could not connect to intake service',
          { started: startedSeen },
        ),
      )
    }

    ws.onclose = (event) => {
      if (settled) {
        return
      }
      if (event.code === 4401 || event.code === 4403) {
        notifyBackendAuthMismatch()
        fail(new BackendAuthError())
        return
      }
      if (!event.wasClean) {
        const copying = path.includes('/execute/')
        if (startedSeen && copying) {
          fail(new IntakeWebSocketError(LOST_WHILE_COPYING, { started: true }))
          return
        }
        notifyBackendUnreachable()
        fail(new BackendUnreachableError())
      }
    }
  })
}

export async function scanIntake(
  showPath: string,
  sourcePath: string,
  onProgress?: (progress: IntakeScanProgress) => void,
): Promise<IntakeScanResult> {
  const payload: Record<string, string> = {
    show_path: showPath,
    source_path: sourcePath,
  }
  try {
    return await intakeWebSocket<IntakeScanResult>(
      '/api/intake/scan/ws',
      payload,
      (data) => {
        if (data.type === 'progress') {
          onProgress?.({
            current: Number(data.current ?? 0),
            total: Number(data.total ?? 0),
            filename: String(data.filename ?? ''),
          })
        }
      },
    )
  } catch (err) {
    if (err instanceof BackendAuthError) {
      throw err
    }
    if (err instanceof IntakeWebSocketError && err.serverRejected) {
      throw err
    }
    if (!(err instanceof IntakeWebSocketError) && !(err instanceof BackendUnreachableError)) {
      throw err
    }
    const result = await apiRequest<IntakeScanResult>('/api/intake/scan', {
      method: 'POST',
      body: JSON.stringify({
        show_path: showPath,
        source_path: sourcePath,
      }),
    })
    onProgress?.({
      current: result.plans.length,
      total: result.plans.length,
      filename: '',
    })
    return result
  }
}

export async function executeIntake(
  showPath: string,
  sourcePath: string,
  scanId: string,
  onProgress?: (progress: IntakeCopyProgress) => void,
): Promise<IntakeExecuteResult> {
  try {
    return await intakeWebSocket<IntakeExecuteResult>(
      '/api/intake/execute/ws',
      {
        show_path: showPath,
        source_path: sourcePath,
        scan_id: scanId,
      },
      (data) => {
        if (data.type === 'progress') {
          onProgress?.({
            current: Number(data.current ?? 0),
            total: Number(data.total ?? 0),
            filename: String(data.filename ?? ''),
            status: (data.status as IntakeCopyProgress['status']) ?? 'done',
            bytes_copied: Number(data.bytes_copied ?? 0),
            bytes_total: Number(data.bytes_total ?? 0),
            job_bytes_copied: Number(data.job_bytes_copied ?? 0),
            job_bytes_total: Number(data.job_bytes_total ?? 0),
            message: data.message ? String(data.message) : undefined,
          })
        }
      },
    )
  } catch (err) {
    if (err instanceof BackendAuthError) {
      throw err
    }
    if (!(err instanceof IntakeWebSocketError) && !(err instanceof BackendUnreachableError)) {
      throw err
    }
    if (err instanceof IntakeWebSocketError && (err.serverRejected || !shouldFallbackToHttp(err.started))) {
      throw err
    }
    return apiRequest<IntakeExecuteResult>('/api/intake/execute', {
      method: 'POST',
      body: JSON.stringify({
        show_path: showPath,
        source_path: sourcePath,
        scan_id: scanId,
      }),
    })
  }
}

export function pickFolderFromServer(title = 'Select folder'): Promise<string | null> {
  const params = new URLSearchParams({ title })
  return apiRequest<{ cancelled: boolean; path: string | null }>(
    `/api/system/pick-folder?${params}`,
  ).then((data) => (data.cancelled || !data.path ? null : data.path))
}

export function openIntakeLog(logPath: string): Promise<{ opened: boolean; log_path: string }> {
  return apiRequest('/api/intake/open-log', {
    method: 'POST',
    body: JSON.stringify({ log_path: logPath }),
  })
}

// --- Config Editor ---

export type ScreenExpectedSpecs = {
  framerate: number | null
  color_space: string | null
  color_range: string | null
  audio_sample_rate: number | null
  audio_channels: number | null
}

/** Optional test pattern fields (Test Pattern Generator). All are optional in show_config.json. */
export type ScreenType = 'led' | 'projection' | 'display'

export type PatternStyle = 'led_color' | 'led_gray' | 'projection' | 'projection_blend'

export type BlendLayout = {
  displays: { cols: number; rows: number }
  display_resolution: string
  overlap?: { x: number; y: number }
}

export type PatternInfoSettings = {
  /** Master switch for the whole info block. */
  enabled?: boolean
  project_name?: boolean
  /** Custom project name line. Blank or missing uses the show name. */
  project_name_override?: string
  screen_id?: boolean
  display_name?: boolean
  resolution?: boolean
  count?: boolean
  ratio?: boolean
  generated?: boolean
  size_percent?: number
}

export type PatternLayerSettings = {
  panel_labels?: boolean
  edge_labels?: boolean
  circles?: boolean
  diagonals?: boolean
  crosshair?: boolean
  grid?: boolean
}

export type PatternLedGraySettings = {
  panel_color_1?: string
  panel_color_2?: string
  grid_color?: string
  text_color?: string
  crosshair_color?: string
  grid_line_px?: number
  crosshair_px?: number
  /** null means the crosshair spans the whole screen. */
  crosshair_length_px?: number | null
}

export type PatternHorizontalLineSettings = {
  enabled?: boolean
  color?: string
  thickness_px?: number
  y_percent?: number
  /** false draws the line under the info block; true draws it on top. */
  above_info_block?: boolean
}

/** Show-wide test pattern defaults, and the same shape used by per-screen overrides. */
export type TestPatternSettings = {
  info?: PatternInfoSettings
  layers?: PatternLayerSettings
  projection?: { square_px?: number }
  led_gray?: PatternLedGraySettings
  horizontal_line?: PatternHorizontalLineSettings
  reference_in_spec?: boolean
}

export type ScreenTestPattern = {
  style?: PatternStyle
  overrides?: TestPatternSettings
}

export type ShowConfigData = {
  schema_version: number
  preset: string
  show_name: string
  show_date: string
  operator: { name: string; email: string; company_name?: string }
  expected_specs: {
    framerate: number | null
    color_space: string | null
    color_range: string | null
    audio_sample_rate: number | null
    audio_channels: number | null
  }
  expected_codecs: string[]
  preferred_codecs: string[]
  screens: {
    /** Client-only key for the screens editor. Never written to show_config.json. */
    uid?: string
    id: string
    name?: string
    resolution?: string
    expected_specs?: ScreenExpectedSpecs
    screen_type?: ScreenType
    panel_resolution?: string
    blend?: BlendLayout
    test_pattern?: ScreenTestPattern
    /** Optional manual accent color, #RRGGBB. Omitted means the automatic palette color. */
    color?: string
    /** Optional note printed in the Notes column of the delivery spec screen table. */
    notes?: string
  }[]
  test_patterns?: TestPatternSettings
  validation_strictness: Record<string, string>
  intake?: {
    mode: 'routed' | 'flat'
  }
  output_specs?: {
    mode: 'uniform' | 'per_screen'
  }
  delivery?: {
    show_token?: string | null
    optional_screen_notes?: string | null
    vendor_notes?: string | null
    /**
     * Optional Color Space row text for the delivery spec. Omitted keeps the automatic
     * row, an empty string leaves the row out, and text such as Rec.709 is printed as-is.
     */
    color_space?: string | null
  }
  filename_convention?: {
    enabled: boolean
    tokens?: string[]
    formats?: {
      version?: { prefix?: string }
      date?: string
      content?: { allow_loop_suffix?: boolean }
    }
  }
  expected_media?: {
    accept_stills: boolean
    image_extensions: string[]
    allow_image_sequences: boolean
    video_extensions?: string[]
  }
}

export type PresetData = {
  preset_name: string
  preset_description: string
  expected_specs: ShowConfigData['expected_specs']
  expected_codecs: string[]
  preferred_codecs: string[]
  validation_strictness: Record<string, string>
  source: string
}

export type ScreenRangeRow = {
  id: string
  exists: boolean
  skipped: boolean
  reason: string
}

export type ScreenAspect = {
  width: number
  height: number
  label: string
}

export type ScreenRangePreview = {
  resolution: string
  aspect: ScreenAspect | null
  framerate: number | null
  codecs: string[]
  rows: ScreenRangeRow[]
  create_count: number
  skip_count: number
}

export function fetchShowConfig(path: string): Promise<ShowConfigData> {
  return apiRequest<ShowConfigData>(`/api/shows/config?path=${encodeURIComponent(path)}`)
}

export function suggestNextScreenToken(
  existingIds: string[],
  sourceId: string,
): Promise<{ token: string }> {
  return apiRequest('/api/shows/screens/next-token', {
    method: 'POST',
    body: JSON.stringify({ existing_ids: existingIds, source_id: sourceId }),
  })
}

export function previewScreenRange(body: {
  existing_ids: string[]
  start: string
  end: string
  resolution: string
  framerate: number | null
  codecs: string[]
}): Promise<ScreenRangePreview> {
  return apiRequest('/api/shows/screens/preview-range', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export type ScreenIssue = {
  index: number | null
  field: 'id' | 'name' | 'resolution' | 'specs' | 'screens'
  message: string
  level: 'error' | 'warning'
}

export type ScreenValidation = {
  ok: boolean
  errors: ScreenIssue[]
  warnings: ScreenIssue[]
}

/** Check screens with the same Python rules a save uses. */
export function validateScreenList(body: {
  screens: ShowConfigData['screens']
  intake_mode: string
}): Promise<ScreenValidation> {
  return apiRequest('/api/shows/screens/validate', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function saveShowConfig(
  path: string,
  config: ShowConfigData,
): Promise<{ path: string; config_path: string }> {
  return apiRequest('/api/shows/config', {
    method: 'PUT',
    body: JSON.stringify({ path, config }),
  })
}

export function openShowConfig(path: string): Promise<{ opened: boolean; config_path: string }> {
  return apiRequest('/api/shows/open-config', {
    method: 'POST',
    body: JSON.stringify({ path }),
  })
}

export function fetchPresets(): Promise<{ builtin: PresetData[]; custom: PresetData[] }> {
  return apiRequest('/api/presets')
}

export function applyPreset(
  presetName: string,
  config: ShowConfigData,
): Promise<{ config: ShowConfigData }> {
  return apiRequest('/api/presets/apply', {
    method: 'POST',
    body: JSON.stringify({ preset_name: presetName, config }),
  })
}

export function saveCustomPreset(
  presetName: string,
  config: ShowConfigData,
): Promise<{ preset_name: string; path: string }> {
  return apiRequest('/api/presets/custom', {
    method: 'POST',
    body: JSON.stringify({ preset_name: presetName, config }),
  })
}

export function importPresetFile(filePath: string): Promise<PresetData> {
  return apiRequest('/api/presets/import', {
    method: 'POST',
    body: JSON.stringify({ path: filePath }),
  })
}

export function fetchCodecIdentifiers(): Promise<{ identifiers: string[] }> {
  return apiRequest('/api/codecs')
}

export function openPathInExplorer(path: string): Promise<{ opened: boolean; path: string }> {
  return apiRequest('/api/system/open-path', {
    method: 'POST',
    body: JSON.stringify({ path }),
  })
}

export type SpecGenerateResult = {
  path: string
  output_path: string
  show_name: string
  next_version?: string
}

export type SpecSheetOptions = {
  folder_structure: boolean
  naming_convention: boolean
  test_render: boolean
  screen_notes_column: boolean
}

export function generateSpec(
  showPath: string,
  options?: { version?: string; initials?: string; options?: SpecSheetOptions },
): Promise<SpecGenerateResult> {
  return apiRequest('/api/spec/generate', {
    method: 'POST',
    body: JSON.stringify({
      path: showPath,
      version: options?.version ?? null,
      initials: options?.initials ?? '',
      options: options?.options ?? null,
    }),
  })
}

export function fetchNextSpecVersion(
  showPath: string,
): Promise<{ show_name: string; next_version: string; filename: string }> {
  const params = new URLSearchParams({ path: showPath })
  return apiRequest(`/api/spec/next-version?${params}`)
}

export type UserPreferences = {
  company_name: string
  operator_name: string
  operator_email: string
}

export function fetchPreferences(): Promise<UserPreferences> {
  return apiRequest('/api/preferences')
}

export function savePreferences(prefs: UserPreferences): Promise<UserPreferences> {
  return apiRequest('/api/preferences', {
    method: 'PUT',
    body: JSON.stringify(prefs),
  })
}

export function openSpecFile(outputPath: string): Promise<{ opened: boolean; path: string }> {
  return apiRequest('/api/spec/open', {
    method: 'POST',
    body: JSON.stringify({ path: outputPath }),
  })
}

export function formatSpecError(err: unknown): string {
  return describeApiError(err)
}

export function pickFileFromServer(
  title = 'Select file',
  filetypes = 'JSON files|*.json|All files|*.*',
): Promise<string | null> {
  const params = new URLSearchParams({ title, filetypes })
  return apiRequest<{ cancelled: boolean; path: string | null }>(
    `/api/system/pick-file?${params}`,
  ).then((data) => (data.cancelled || !data.path ? null : data.path))
}

export function formatConfigError(err: unknown): string {
  return describeApiError(err)
}

const OLDER_BACKEND_MESSAGE =
  'The backend is older than this app. Close the app and open it again from the shortcut.'

const UNREACHABLE_MESSAGE =
  "Can't reach the Show Media Intake backend. It will try again on its own."

const GENERIC_ERROR = 'Something went wrong. Try that again.'

const LEAKED_ERROR = /bad gateway|failed to fetch|not found|econnrefused|gateway timeout|service unavailable/i

export function describeApiError(err: unknown): string {
  console.debug(err)
  if (errorCode(err) === 'scan_expired') {
    return SCAN_EXPIRED_MESSAGE
  }
  if (err instanceof IntakeWebSocketError && err.message === LOST_WHILE_COPYING) {
    return LOST_WHILE_COPYING
  }
  if (err instanceof BackendAuthError || (err instanceof ApiError && err.status === 401)) {
    return 'The app and its backend no longer match. Close every Show Media Intake window and open the app again.'
  }
  if (
    err instanceof BackendUnreachableError ||
    err instanceof TypeError ||
    (err instanceof ApiError && (err.status === 502 || err.status === 503 || err.status === 504))
  ) {
    return UNREACHABLE_MESSAGE
  }
  if (err instanceof ApiError && err.status === 404) {
    return OLDER_BACKEND_MESSAGE
  }
  if (err instanceof ApiError || err instanceof IntakeWebSocketError) {
    if (LEAKED_ERROR.test(err.message) || /^\d{3}$/.test(err.message.trim())) {
      return GENERIC_ERROR
    }
    return err.message
  }
  if (err instanceof Error && LEAKED_ERROR.test(err.message)) {
    return UNREACHABLE_MESSAGE
  }
  return GENERIC_ERROR
}

// --- Test patterns ---

export type TestPatternIssue = {
  index: number | null
  field: string
  message: string
  level: 'error' | 'warning'
}

export type TestPatternScreenResult = {
  index: number | null
  id: string | null
  style: PatternStyle
  screen_type: ScreenType
  canvas: { width: number; height: number } | null
  settings: TestPatternSettings & {
    style: PatternStyle
    screen_type: ScreenType
    panel_resolution: string
    blend: BlendLayout | null
  }
  derived: Record<string, unknown>
  lines: Record<string, string>
  filename: string | null
  folder: string
  render: 'ok' | 'warn_large' | 'too_large'
  errors: { field: string; message: string }[]
  warnings: string[]
}

export type TestPatternCheckResult = {
  ok: boolean
  errors: TestPatternIssue[]
  warnings: TestPatternIssue[]
  folder: string
  screens: TestPatternScreenResult[]
}

/** Validate and resolve test pattern settings. Nothing is written to disk. */
export function checkTestPatterns(body: {
  show_name: string
  screens: ShowConfigData['screens']
  test_patterns?: TestPatternSettings
}): Promise<TestPatternCheckResult> {
  return apiRequest('/api/test-patterns/check', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export type TestPatternOnExists = 'ask' | 'replace' | 'skip' | 'version'

export type TestPatternPlanItem = {
  index: number
  screen_id: string
  canvas: { width: number; height: number } | null
  filename: string | null
  exists: boolean
  action: 'write' | 'replace' | 'skip' | 'version' | 'ask' | 'error'
  error: string | null
  render: 'ok' | 'warn_large' | 'too_large'
  resolved: TestPatternScreenResult
}

export type TestPatternPlanResult = {
  plan_id: string | null
  folder: string
  needs_decision: boolean
  existing_files: string[]
  items: TestPatternPlanItem[]
  errors: { screen_id: string; message: string }[]
  warnings: TestPatternIssue[]
}

export type TestPatternUploadResult = {
  file: string
  path: string
  bytes: number
  replaced: boolean
}

/** Plan a test-pattern PNG export for a show. Does not write files. */
export function planTestPatterns(body: {
  path: string
  show_name: string
  screens: ShowConfigData['screens']
  test_patterns?: TestPatternSettings
  screen_ids?: string[]
  on_exists?: TestPatternOnExists
}): Promise<TestPatternPlanResult> {
  return apiRequest('/api/test-patterns/plan', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

/** Upload a rendered PNG blob for a planned screen item. */
export function uploadTestPatternPng(
  planId: string,
  index: number,
  pngBlob: Blob,
): Promise<TestPatternUploadResult> {
  return apiRequest(`/api/test-patterns/plan/${encodeURIComponent(planId)}/items/${index}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'image/png' },
    body: pngBlob,
  })
}

export function fetchDeliveryKitPreview(showPath: string): Promise<DeliveryKitPreview> {
  const params = new URLSearchParams({ path: showPath })
  return apiRequest(`/api/delivery-kit/preview?${params}`)
}

export type DeliveryKitBuildBody = {
  path: string
  zip_filename?: string | null
  include_spec_doc: boolean
  spec_doc_path?: string | null
  generate_spec_if_missing?: boolean
  include_pattern_paths: string[]
  extra_file_paths: string[]
  extra_uploads: { filename: string; content_base64: string }[]
}

export function buildDeliveryKit(body: DeliveryKitBuildBody): Promise<DeliveryKitBuildResult> {
  return apiRequest('/api/delivery-kit/build', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}
