import { useMemo, useState, type CSSProperties } from 'react'
import type { ShowConfigData, TestPatternSettings } from '../../lib/api'
import { screenRowKey } from '../screens/screenList'
import { screenAccentFor } from '../screens/screenMotion'
import { useTestPatternExport } from '../screens/useTestPatternExport'
import { ExportTestPatternsFeedback } from '../screens/ExportTestPatternsControl'
import { DraftNumberInput, MathNumberInput } from './DraftNumberInput'
import { PatternPreview } from './PatternPreview'
import { PatternControlGroups } from './PatternControlGroups'
import { useTestPatternCheck } from './useTestPatternCheck'
import {
  applyBlendResolutionToScreen,
  blendFitWarnings,
  blendOverscanNote,
  computeBlendCanvasResolution,
  DEFAULT_BLEND_LAYOUT,
  effectiveScreenStyle,
  effectiveScreenType,
  fieldErrorsForScreen,
  formatWxH,
  isGroupUsingDefaults,
  parseWxH,
  resolvedScreenSettings,
  resolvedShowDefaults,
  screenStyleBadge,
  setGroupUseDefaults,
  setScreenStyle,
  STYLE_OPTIONS,
  updateScreenBlend,
  updateScreenGroupOverride,
  updateShowDefaultGroup,
  type OverrideGroupKey,
  type ScreenDraft,
} from './testPatternState'

const SCREEN_TYPE_LABELS: Record<string, string> = {
  led: 'LED',
  projection: 'Projection',
  display: 'Display',
}

export type TestPatternsTabProps = {
  showPath: string
  showName: string
  screens: ShowConfigData['screens']
  testPatterns: TestPatternSettings | undefined
  active: boolean
  onScreensChange: (screens: ShowConfigData['screens']) => void
  onTestPatternsChange: (next: TestPatternSettings) => void
}

export function TestPatternsTab({
  showPath,
  showName,
  screens,
  testPatterns,
  active,
  onScreensChange,
  onTestPatternsChange,
}: TestPatternsTabProps) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [editingDefaults, setEditingDefaults] = useState(false)

  const selectedIndex = useMemo(() => {
    if (screens.length === 0) return -1
    if (selectedKey) {
      const idx = screens.findIndex((s, i) => screenRowKey(s, i) === selectedKey)
      if (idx >= 0) return idx
    }
    return 0
  }, [screens, selectedKey])

  const selectedScreen = selectedIndex >= 0 ? screens[selectedIndex] : null
  const activeScreenKey = selectedScreen ? screenRowKey(selectedScreen, selectedIndex) : ''

  const exporter = useTestPatternExport({
    showPath,
    showName,
    screens,
    testPatterns,
  })

  const checkState = useTestPatternCheck(showName, screens, testPatterns, active)

  const selectedChecked =
    selectedIndex >= 0 ? checkState.result?.screens[selectedIndex] : undefined

  const fieldErrors = useMemo(
    () => fieldErrorsForScreen(selectedChecked),
    [selectedChecked],
  )

  const showDefaultsResolved = useMemo(
    () => resolvedShowDefaults(testPatterns),
    [testPatterns],
  )

  const selectedResolved = useMemo(
    () =>
      selectedScreen
        ? resolvedScreenSettings(selectedScreen, testPatterns, selectedChecked)
        : showDefaultsResolved,
    [selectedScreen, testPatterns, selectedChecked, showDefaultsResolved],
  )

  function updateSelectedScreen(updater: (s: ScreenDraft) => ScreenDraft) {
    if (selectedIndex < 0 || !selectedScreen) return
    const next = screens.slice()
    next[selectedIndex] = updater(selectedScreen)
    onScreensChange(next)
  }

  function handleToggleUseDefaults(group: OverrideGroupKey, useDefaults: boolean) {
    updateSelectedScreen((s) =>
      setGroupUseDefaults(s, group, useDefaults, selectedResolved[group]),
    )
  }

  const activeStyle = selectedScreen ? effectiveScreenStyle(selectedScreen) : 'projection'
  const activeScreenType = selectedScreen ? effectiveScreenType(selectedScreen) : 'projection'
  const showPanelSize =
    activeScreenType === 'led' || activeStyle === 'led_color' || activeStyle === 'led_gray'
  // On a non-LED screen the panel size only sets the grid squares, so say so.
  const panelIsLed = activeScreenType === 'led'
  const panelSizeLabel = panelIsLed ? 'Panel size (px)' : 'Grid / Tile size (px)'
  const panelCountNoun = panelIsLed ? 'panels' : 'tiles'
  const screenTypeLabel = SCREEN_TYPE_LABELS[activeScreenType] ?? activeScreenType

  const panelDims = parseWxH(selectedScreen?.panel_resolution) ?? { w: 192, h: 192 }
  const derivedPanels = selectedChecked?.derived?.panels as
    | { cols?: number; rows?: number; count?: number }
    | undefined

  const blendLayout = selectedScreen?.blend ?? DEFAULT_BLEND_LAYOUT
  const blendDisplayDims = parseWxH(blendLayout.display_resolution) ?? { w: 1920, h: 1080 }
  const derivedBlendCanvas = computeBlendCanvasResolution(blendLayout)
  const blendWarnings = selectedScreen ? blendFitWarnings(selectedScreen) : []
  const blendNote = selectedScreen ? blendOverscanNote(selectedScreen) : null
  const blendMatchesResolution = Boolean(
    derivedBlendCanvas &&
      selectedScreen?.resolution?.trim().toLowerCase() === derivedBlendCanvas.text.toLowerCase(),
  )

  function updateBlend(patch: Parameters<typeof updateScreenBlend>[1]) {
    updateSelectedScreen((s) => updateScreenBlend(s, patch))
  }

  return (
    <div className="test-patterns-tab">
      <div className="tp-topbar">
        <div className="tp-topbar-title">
          <h2>Test Patterns</h2>
          <p className="tp-subtitle">
            Configure and export pixel-exact test patterns for each screen.
          </p>
        </div>
        <div className="tp-topbar-actions">
          <button
            type="button"
            className={`btn-secondary tp-defaults-btn${editingDefaults ? ' tp-defaults-btn-active' : ''}`}
            aria-pressed={editingDefaults}
            onClick={() => setEditingDefaults((v) => !v)}
          >
            Defaults for all screens
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={exporter.running || screens.length === 0}
            onClick={exporter.startExport}
          >
            {exporter.running ? (exporter.progressLabel ?? 'Exporting…') : 'Export all'}
          </button>
        </div>
      </div>

      <ExportTestPatternsFeedback
        pendingFiles={exporter.pendingFiles}
        feedback={exporter.feedback}
        onConfirm={exporter.confirmDecision}
        onCancel={exporter.cancelDecision}
        onDismissFeedback={exporter.clearFeedback}
      />

      {checkState.error && (
        <div className="banner banner-warn" role="status">
          {checkState.error}
        </div>
      )}

      <div className="tp-workspace">
        <aside className="tp-screen-list" aria-label="Screens">
          {screens.length === 0 ? (
            <div className="tp-empty-list">
              No screens yet. Add screens on the Screens tab to configure test patterns.
            </div>
          ) : (
            <div role="list" className="tp-screen-rows">
              {screens.map((screen, index) => {
                const key = screenRowKey(screen, index)
                const isSelected = !editingDefaults && index === selectedIndex
                const accent = screenAccentFor(screen, index)
                const rowStyle = { '--tp-accent': accent } as CSSProperties
                const screenId = screen.id.trim()
                return (
                  <div
                    key={key}
                    role="listitem"
                    className={`tp-screen-row${isSelected ? ' tp-screen-row-active' : ''}`}
                    style={rowStyle}
                  >
                    <button
                      type="button"
                      className="tp-screen-row-main"
                      aria-current={isSelected ? 'true' : undefined}
                      onClick={() => {
                        setSelectedKey(key)
                        setEditingDefaults(false)
                      }}
                    >
                      <div className="tp-screen-row-top">
                        <span className="tp-screen-id">{screenId || 'Untitled screen'}</span>
                        {screen.name?.trim() && (
                          <span className="tp-screen-name">{screen.name.trim()}</span>
                        )}
                      </div>
                      <div className="tp-screen-row-meta">
                        <span className="tp-screen-res">
                          {screen.resolution?.trim() || 'No resolution'}
                        </span>
                        <span className="tp-style-badge">{screenStyleBadge(screen)}</span>
                      </div>
                    </button>
                    <button
                      type="button"
                      className="tp-row-export"
                      title={
                        screenId
                          ? `Export ${screenId} test pattern PNG`
                          : 'Set a screen ID to export'
                      }
                      aria-label={
                        screenId
                          ? `Export ${screenId} test pattern PNG`
                          : 'Export test pattern for untitled screen'
                      }
                      disabled={exporter.running || !screenId}
                      onClick={(e) => {
                        e.stopPropagation()
                        exporter.exportScreens([screenId])
                      }}
                    >
                      Export
                    </button>
                  </div>
                )
              })}
            </div>
          )}
        </aside>

        <section className="tp-detail" aria-label="Test pattern settings">
          {editingDefaults ? (
            <div className="tp-defaults-pane">
              <div className="tp-defaults-header">
                <div>
                  <h3>Defaults for all screens</h3>
                  <p className="tp-subtitle">
                    Applied to every screen unless that screen overrides a group.
                  </p>
                </div>
                {screens.length > 0 && (
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => setEditingDefaults(false)}
                  >
                    Back to selected screen
                  </button>
                )}
              </div>

              <PatternControlGroups
                mode="defaults"
                showName={showName}
                info={showDefaultsResolved.info}
                layers={showDefaultsResolved.layers}
                horizontalLine={showDefaultsResolved.horizontal_line}
                projection={showDefaultsResolved.projection}
                ledGray={showDefaultsResolved.led_gray}
                onChangeInfo={(patch) =>
                  onTestPatternsChange(updateShowDefaultGroup(testPatterns, 'info', patch))
                }
                onChangeLayers={(patch) =>
                  onTestPatternsChange(updateShowDefaultGroup(testPatterns, 'layers', patch))
                }
                onChangeHorizontalLine={(patch) =>
                  onTestPatternsChange(
                    updateShowDefaultGroup(testPatterns, 'horizontal_line', patch),
                  )
                }
                onChangeProjection={(patch) =>
                  onTestPatternsChange(updateShowDefaultGroup(testPatterns, 'projection', patch))
                }
                onChangeLedGray={(patch) =>
                  onTestPatternsChange(updateShowDefaultGroup(testPatterns, 'led_gray', patch))
                }
              />
            </div>
          ) : selectedScreen ? (
            <div className="tp-screen-pane">
              <div className="tp-pane-left">
              <div className="tp-top-controls">
                <div className="tp-field-block">
                  <span className="tp-field-label">Style</span>
                  <div className="tp-segmented" role="group" aria-label="Pattern style">
                    {STYLE_OPTIONS.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        className={`tp-seg-btn${activeStyle === opt.value ? ' tp-seg-btn-active' : ''}`}
                        aria-pressed={activeStyle === opt.value}
                        onClick={() =>
                          updateSelectedScreen((s) => setScreenStyle(s, opt.value))
                        }
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="tp-type-panel-row">
                  <div className="tp-field-block">
                    <span className="tp-field-label">Screen Type</span>
                    <span
                      className="tp-type-badge"
                      title="Screen type is set on the Screens tab"
                    >
                      {screenTypeLabel}
                    </span>
                    <span className="tp-type-hint">Set on the Screens tab</span>
                  </div>

                  {showPanelSize && (
                    <div className="tp-field-block">
                      <span className="tp-field-label">{panelSizeLabel}</span>
                      <div className="tp-panel-size-inputs">
                        <MathNumberInput
                            key={`${activeScreenKey}-num-1`}
                          aria-label={panelIsLed ? 'Panel width in pixels' : 'Grid tile width in pixels'}
                            minValue={1}
                            value={panelDims.w}
                            onCommit={(rawValue) => {
                            const w = Math.round(Number(rawValue))
                            if (Number.isFinite(w) && w > 0) {
                              updateSelectedScreen((s) => ({
                                ...s,
                                panel_resolution: formatWxH(w, panelDims.h),
                              }))
                            }
                            }}
                          />
                        <span className="tp-times" aria-hidden="true">×</span>
                        <MathNumberInput
                            key={`${activeScreenKey}-num-2`}
                          aria-label={panelIsLed ? 'Panel height in pixels' : 'Grid tile height in pixels'}
                            minValue={1}
                            value={panelDims.h}
                            onCommit={(rawValue) => {
                            const h = Math.round(Number(rawValue))
                            if (Number.isFinite(h) && h > 0) {
                              updateSelectedScreen((s) => ({
                                ...s,
                                panel_resolution: formatWxH(panelDims.w, h),
                              }))
                            }
                            }}
                          />
                        {derivedPanels?.cols && derivedPanels?.rows && (
                          <span className="tp-derived-readout">
                            {derivedPanels.cols} × {derivedPanels.rows} {panelCountNoun}
                          </span>
                        )}
                      </div>
                      <span className="tp-panel-size-hint">Math ok: *, /, +, -</span>
                      {fieldErrors['panel_resolution'] && (
                        <div className="tp-field-error" role="alert">
                          {fieldErrors['panel_resolution']}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>

              <PatternPreview
                screenKey={activeScreenKey}
                checked={selectedChecked}
                checking={checkState.checking}
                hasResolution={Boolean(selectedScreen.resolution?.trim())}
              />

              </div>

              <div className="tp-pane-right">
              {activeStyle === 'projection_blend' && (
                <section className="tp-group tp-blend-group">
                  <div className="tp-group-header">
                    <h3>Blend Layout</h3>
                    {derivedBlendCanvas && (
                      <span className="tp-derived-readout">
                        Canvas: {derivedBlendCanvas.width} × {derivedBlendCanvas.height} px
                      </span>
                    )}
                  </div>
                  <div className="tp-blend-grid">
                    <label className="tp-num-field">
                      <span>Projectors</span>
                      <DraftNumberInput
                          key={`${activeScreenKey}-num-3`}
                          minValue={1}
                          value={blendLayout.displays.cols}
                          onCommit={(rawValue) => {
                          const cols = Math.round(Number(rawValue))
                          updateBlend({
                            displays: { ...blendLayout.displays, cols },
                          })
                          }}
                        />
                    </label>
                    <label className="tp-num-field">
                      <span>Rows</span>
                      <DraftNumberInput
                          key={`${activeScreenKey}-num-4`}
                          minValue={1}
                          value={blendLayout.displays.rows}
                          onCommit={(rawValue) => {
                          const rows = Math.round(Number(rawValue))
                          updateBlend({
                            displays: { ...blendLayout.displays, rows },
                          })
                          }}
                        />
                    </label>
                    <label className="tp-num-field">
                      <span>Display W (px)</span>
                      <DraftNumberInput
                          key={`${activeScreenKey}-num-5`}
                          minValue={1}
                          value={blendDisplayDims.w}
                          onCommit={(rawValue) => {
                          const w = Math.round(Number(rawValue))
                          updateBlend({
                            display_resolution: formatWxH(w, blendDisplayDims.h),
                          })
                          }}
                        />
                    </label>
                    <label className="tp-num-field">
                      <span>Display H (px)</span>
                      <DraftNumberInput
                          key={`${activeScreenKey}-num-6`}
                          minValue={1}
                          value={blendDisplayDims.h}
                          onCommit={(rawValue) => {
                          const h = Math.round(Number(rawValue))
                          updateBlend({
                            display_resolution: formatWxH(blendDisplayDims.w, h),
                          })
                          }}
                        />
                    </label>
                    <label className="tp-num-field">
                      <span>Overlap X (px)</span>
                      <DraftNumberInput
                          key={`${activeScreenKey}-num-7`}
                          minValue={0}
                          value={blendLayout.overlap?.x ?? 0}
                          onCommit={(rawValue) => {
                          const x = Math.round(Number(rawValue))
                          updateBlend({
                            overlap: { x, y: blendLayout.overlap?.y ?? 0 },
                          })
                          }}
                        />
                    </label>
                    <label className="tp-num-field">
                      <span>Overlap Y (px)</span>
                      <DraftNumberInput
                          key={`${activeScreenKey}-num-8`}
                          minValue={0}
                          value={blendLayout.overlap?.y ?? 0}
                          onCommit={(rawValue) => {
                          const y = Math.round(Number(rawValue))
                          updateBlend({
                            overlap: { x: blendLayout.overlap?.x ?? 0, y },
                          })
                          }}
                        />
                    </label>
                  </div>
                  {blendNote && (
                    <div className="tp-blend-note" role="status">
                      {blendNote}
                    </div>
                  )}
                  {blendWarnings.length > 0 && (
                    <div className="tp-blend-warnings" role="status">
                      {blendWarnings.map((w) => (
                        <div key={w} className="tp-field-warning">
                          {w}
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="tp-blend-actions">
                    {derivedBlendCanvas && blendMatchesResolution ? (
                      <span className="tp-blend-synced">
                        Overlap is fitted to the screen resolution ({selectedScreen.resolution})
                      </span>
                    ) : (
                      derivedBlendCanvas &&
                      !blendNote &&
                      selectedScreen.resolution?.trim() && (
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => updateSelectedScreen(applyBlendResolutionToScreen)}
                        >
                          Set resolution from blend layout
                        </button>
                      )
                    )}
                  </div>
                  {(fieldErrors['blend'] ||
                    fieldErrors['blend.displays.cols'] ||
                    fieldErrors['blend.displays.rows'] ||
                    fieldErrors['blend.display_resolution'] ||
                    fieldErrors['blend.overlap.x'] ||
                    fieldErrors['blend.overlap.y'] ||
                    fieldErrors['resolution']) && (
                    <div className="tp-field-error" role="alert">
                      {fieldErrors['blend'] ??
                        fieldErrors['blend.displays.cols'] ??
                        fieldErrors['blend.displays.rows'] ??
                        fieldErrors['blend.display_resolution'] ??
                        fieldErrors['blend.overlap.x'] ??
                        fieldErrors['blend.overlap.y'] ??
                        fieldErrors['resolution']}
                    </div>
                  )}
                </section>
              )}

              <PatternControlGroups
                key={activeScreenKey}
                mode="screen"
                style={activeStyle}
                showName={showName}
                info={selectedResolved.info}
                layers={selectedResolved.layers}
                horizontalLine={selectedResolved.horizontal_line}
                projection={selectedResolved.projection}
                ledGray={selectedResolved.led_gray}
                isUsingDefaults={(group) => isGroupUsingDefaults(selectedScreen, group)}
                onToggleUseDefaults={handleToggleUseDefaults}
                onChangeInfo={(patch) =>
                  updateSelectedScreen((s) => updateScreenGroupOverride(s, 'info', patch, selectedResolved.info))
                }
                onChangeLayers={(patch) =>
                  updateSelectedScreen((s) => updateScreenGroupOverride(s, 'layers', patch, selectedResolved.layers))
                }
                onChangeHorizontalLine={(patch) =>
                  updateSelectedScreen((s) =>
                    updateScreenGroupOverride(s, 'horizontal_line', patch, selectedResolved.horizontal_line),
                  )
                }
                onChangeProjection={(patch) =>
                  updateSelectedScreen((s) => updateScreenGroupOverride(s, 'projection', patch, selectedResolved.projection))
                }
                onChangeLedGray={(patch) =>
                  updateSelectedScreen((s) => updateScreenGroupOverride(s, 'led_gray', patch, selectedResolved.led_gray))
                }
                fieldErrors={fieldErrors}
              />
              </div>
            </div>
          ) : (
            <div className="tp-empty-detail">
              Select a screen on the left, or click <strong>Defaults for all screens</strong> to configure show-wide defaults.
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
