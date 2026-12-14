declare const __BACKEND_PORT__: string | undefined

const DEFAULT_BACKEND_PORT = 18080

function productionApiBase(): string {
  const port = __BACKEND_PORT__ ? Number(__BACKEND_PORT__) : DEFAULT_BACKEND_PORT
  return `http://127.0.0.1:${port}`
}

const API_BASE =
  import.meta.env.VITE_API_BASE ??
  (import.meta.env.DEV ? '' : productionApiBase())

export type HealthResponse = {
  status: string
  phase?: number
  ffprobe_available: boolean
  user_data_root: string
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

const STALE_BACKEND_MESSAGE =
  'Dashboard API is unavailable. Restart the Python backend with ' +
  'python -m uvicorn backend.main:app --reload --port 18080 ' +
  '(an older process may still be running without Phase 2 routes).'

export function formatDashboardError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 404 && (err.message === 'Not Found' || err.message.includes('Not Found'))) {
      return STALE_BACKEND_MESSAGE
    }
    return err.message
  }
  if (err instanceof Error) {
    return err.message
  }
  return 'Failed to load dashboard'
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

async function apiRequest<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  })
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
): Promise<ShowSummary> {
  return apiRequest<ShowSummary>('/api/shows/create', {
    method: 'POST',
    body: JSON.stringify({
      parent_path: parentPath,
      show_name: showName,
      show_date: showDate,
    }),
  })
}

// --- Intake Delivery ---

export type IntakeAction =
  | 'COPY'
  | 'COPY_WITH_WARNING'
  | 'ROUTE_TO_REVIEW'
  | 'SKIP_IDENTICAL'

export type SpecStatus = 'default' | 'warn' | 'fail'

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
  specs: {
    width: number | null
    height: number | null
    framerate: number | null
    codec: string | null
    media_kind?: string
    probe_succeeded: boolean
    probe_error: string | null
  } | null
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
}

export type IntakeItemOutcome = {
  source: string
  destination: string
  outcome: 'copied' | 'skipped' | 'routed_to_review' | 'failed'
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
    items?: IntakeItemOutcome[]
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
  status: 'copying' | 'done' | 'failed' | 'skipped'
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

const STALE_INTAKE_MESSAGE =
  'Intake API unavailable. Restart the backend: .\\scripts\\start-backend.ps1 ' +
  '(an older process may still be on port 18080 without Phase 4 routes).'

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
  if (errorCode(err) === 'scan_expired') {
    return SCAN_EXPIRED_MESSAGE
  }
  if (err instanceof ApiError) {
    if (err.status === 404) {
      return STALE_INTAKE_MESSAGE
    }
    return err.message
  }
  if (err instanceof IntakeWebSocketError) {
    return err.message
  }
  if (err instanceof Error) {
    return err.message
  }
  return 'Intake operation failed'
}

function intakeWebSocket<TComplete>(
  path: string,
  payload: object,
  onEvent?: (data: Record<string, unknown>) => void,
): Promise<TComplete> {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(`${wsOrigin()}${path}`)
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
      ws.send(JSON.stringify(payload))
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
      if (!settled && !event.wasClean) {
        const copying = path.includes('/execute/')
        fail(
          new IntakeWebSocketError(
            startedSeen && copying ? LOST_WHILE_COPYING : 'Could not connect to intake service',
            { started: startedSeen },
          ),
        )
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
    if (!(err instanceof IntakeWebSocketError) || err.serverRejected) {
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
    if (!(err instanceof IntakeWebSocketError)) {
      throw err
    }
    if (err.serverRejected || !shouldFallbackToHttp(err.started)) {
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
    id: string
    name?: string
    resolution?: string
    expected_specs?: ScreenExpectedSpecs
  }[]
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

export function fetchShowConfig(path: string): Promise<ShowConfigData> {
  return apiRequest<ShowConfigData>(`/api/shows/config?path=${encodeURIComponent(path)}`)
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
}

export function generateSpec(showPath: string): Promise<SpecGenerateResult> {
  return apiRequest('/api/spec/generate', {
    method: 'POST',
    body: JSON.stringify({ path: showPath }),
  })
}

export function openSpecFile(outputPath: string): Promise<{ opened: boolean; path: string }> {
  return apiRequest('/api/spec/open', {
    method: 'POST',
    body: JSON.stringify({ path: outputPath }),
  })
}

const STALE_SPEC_MESSAGE =
  'Spec API unavailable. Restart the backend: .\\scripts\\start-backend.ps1 ' +
  '(an older process may still be on port 18080 without Phase 6 routes).'

export function formatSpecError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 404) {
      return STALE_SPEC_MESSAGE
    }
    return err.message
  }
  if (err instanceof Error) {
    return err.message
  }
  return 'Spec generation failed'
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

const STALE_CONFIG_MESSAGE =
  'Config API unavailable. Restart the backend: .\\scripts\\start-backend.ps1 ' +
  '(an older process may still be on port 18080 without Phase 5 routes).'

export function formatConfigError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 404) {
      return STALE_CONFIG_MESSAGE
    }
    return err.message
  }
  if (err instanceof Error) {
    return err.message
  }
  return 'Config operation failed'
}
