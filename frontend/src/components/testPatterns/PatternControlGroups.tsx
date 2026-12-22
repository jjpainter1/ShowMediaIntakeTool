import type { ReactNode } from 'react'
import type { PatternHorizontalLineSettings, PatternInfoSettings, PatternLayerSettings, PatternLedGraySettings, PatternStyle } from '../../lib/api'
import { DraftNumberInput } from './DraftNumberInput'
import { HORIZONTAL_LINE_SWATCHES, type OverrideGroupKey } from './testPatternState'

type PatternControlGroupsProps = {
  mode: 'screen' | 'defaults'
  style?: PatternStyle
  /** Show name, used as the placeholder for the custom Project Name. */
  showName?: string
  info: Required<PatternInfoSettings>
  layers: Required<PatternLayerSettings>
  horizontalLine: Required<PatternHorizontalLineSettings>
  projection: { square_px: number }
  ledGray: Required<PatternLedGraySettings>
  isUsingDefaults?: (group: OverrideGroupKey) => boolean
  onToggleUseDefaults?: (group: OverrideGroupKey, useDefaults: boolean) => void
  onChangeInfo: (patch: Partial<PatternInfoSettings>) => void
  onChangeLayers: (patch: Partial<PatternLayerSettings>) => void
  onChangeHorizontalLine: (patch: Partial<PatternHorizontalLineSettings>) => void
  onChangeProjection: (patch: { square_px?: number }) => void
  onChangeLedGray: (patch: Partial<PatternLedGraySettings>) => void
  fieldErrors?: Record<string, string>
}

// Helper UI primitives

const ToggleSwitch = ({
  label,
  checked,
  disabled = false,
  onChange,
}: {
  label: string
  checked: boolean
  disabled?: boolean
  onChange: (checked: boolean) => void
}) => (
  <button
    type="button"
    role="switch"
    aria-checked={checked}
    disabled={disabled}
    className={`tp-switch ${checked ? 'tp-switch-on' : ''} ${disabled ? 'tp-switch-disabled' : ''}`}
    onClick={() => !disabled && onChange(!checked)}
  >
    <span className="tp-switch-track" aria-hidden="true">
      <span className="tp-switch-thumb" />
    </span>
    <span className="tp-switch-label">{label}</span>
  </button>
)

const GroupHeader = ({
  title,
  overrideGroupKey,
  mode,
  usingDefaults,
  onToggleUseDefaults,
  action,
}: {
  title: string
  overrideGroupKey?: OverrideGroupKey
  mode: 'screen' | 'defaults'
  usingDefaults?: boolean
  onToggleUseDefaults?: (group: OverrideGroupKey, useDefaults: boolean) => void
  /** Optional control shown on the right side of the header row, e.g. the section on/off switch. */
  action?: ReactNode
}) => (
  <div className="tp-group-header">
    <h3>{title}</h3>
    {mode === 'screen' && overrideGroupKey && usingDefaults === false && (
      <button
        type="button"
        className="tp-reset-defaults"
        title="Go back to the show defaults for this section"
        onClick={() => onToggleUseDefaults?.(overrideGroupKey, true)}
      >
        Reset to defaults
      </button>
    )}
    {action && <div className="tp-group-header-action">{action}</div>}
  </div>
)

const FieldError = ({ message }: { message?: string }) => {
  if (!message) return null
  return <div className="tp-field-error" role="alert">{message}</div>
}

// Helper: color input normalization
const normalizeColorInput = (value: string): string => {
  if (!/^#[0-9a-fA-F]{6}$/.test(value)) return '#00ff00'
  return value.toLowerCase()
}

export const PatternControlGroups = ({
  mode,
  style,
  showName,
  info,
  layers,
  horizontalLine,
  projection,
  ledGray,
  isUsingDefaults,
  onToggleUseDefaults,
  onChangeInfo,
  onChangeLayers,
  onChangeHorizontalLine,
  onChangeProjection,
  onChangeLedGray,
  fieldErrors,
}: PatternControlGroupsProps) => {
  const getInherited = (group: OverrideGroupKey) =>
    mode === 'screen' && isUsingDefaults?.(group)

  // Helper to render toggle pills
  const TogglePill = ({
    label,
    checked,
    onChange,
    disabled = false,
    title,
  }: {
    label: string
    checked: boolean
    onChange: (checked: boolean) => void
    disabled?: boolean
    title?: string
  }) => (
    <button
      type="button"
      role="checkbox"
      title={title}
      aria-checked={checked}
      disabled={disabled}
      className={`tp-toggle-pill ${checked ? 'tp-toggle-pill-active' : ''} ${
        disabled ? 'tp-toggle-pill-disabled' : ''
      }`}
      onClick={() => !disabled && onChange(!checked)}
    >
      {label}
    </button>
  )

  // Helper to render color inputs with swatches
  const ColorInputGroup = ({
    label,
    value,
    onChange,
    errorKey,
    disabled = false,
  }: {
    label: string
    value: string
    onChange: (value: string) => void
    errorKey: string
    disabled?: boolean
  }) => (
    <div className="tp-color-input-group">
      <label>{label}</label>
      <input
        type="color"
        value={normalizeColorInput(value)}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        aria-label={`${label} color picker`}
      />
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="#RRGGBB"
        disabled={disabled}
        aria-label={`${label} hex code`}
      />
      <span className="tp-color-presets">
        {HORIZONTAL_LINE_SWATCHES.slice(0, 3).map((swatch) => (
          <button
            key={swatch.color}
            type="button"
            className={`tp-swatch ${value.toLowerCase() === swatch.color ? 'tp-swatch-active' : ''}`}
            style={{ backgroundColor: swatch.color }}
            onClick={() => onChange(swatch.color)}
            disabled={disabled}
            aria-label={swatch.label}
            title={swatch.label}
          />
        ))}
      </span>
      <FieldError message={fieldErrors?.[errorKey]} />
    </div>
  )

  return (
    <>
      {/* Info block */}
      <section className="tp-group">
        <GroupHeader
          title="Info Block"
          overrideGroupKey="info"
          mode={mode}
          usingDefaults={getInherited('info')}
          onToggleUseDefaults={onToggleUseDefaults}
          action={
            <ToggleSwitch
              label="Show info block"
              checked={info.enabled}
              onChange={(enabled) => onChangeInfo({ enabled })}
            />
          }
        />
        <div
          className="tp-group-body"
        >
          <div
            className={`tp-info-details${
              !info.enabled ? ' tp-dimmed' : ''
            }`}
          >
            {/* 7 info line toggles */}
            {([
              { key: 'project_name', label: 'Project Name' },
              { key: 'screen_id', label: 'Screen ID' },
              { key: 'display_name', label: 'Display Name' },
              { key: 'resolution', label: 'Resolution' },
              { key: 'count', label: 'Count' },
              { key: 'ratio', label: 'Ratio' },
              { key: 'generated', label: 'Generated' },
            ] as const).map((item) => (
              <TogglePill
                key={item.key}
                label={item.label}
                checked={info[item.key]}
                onChange={(checked) =>
                  onChangeInfo({ [item.key]: checked } as Partial<PatternInfoSettings>)
                }
                disabled={!info.enabled}
              />
            ))}

            {/* Custom project name (blank uses the show name) */}
            <div className="tp-project-name-field">
              <label htmlFor={`tp-project-name-${mode}`}>Project Name</label>
              <input
                id={`tp-project-name-${mode}`}
                type="text"
                maxLength={120}
                value={info.project_name_override ?? ''}
                placeholder={showName ? `Default: ${showName}` : 'Default: show name'}
                disabled={!info.enabled}
                onChange={(e) => onChangeInfo({ project_name_override: e.target.value })}
                onBlur={(e) => {
                  const trimmed = e.target.value.trim()
                  if (trimmed !== e.target.value) onChangeInfo({ project_name_override: trimmed })
                }}
              />
            </div>
            <FieldError message={fieldErrors?.['info.project_name_override']} />

            {/* Size slider */}
            <div className="tp-size-control">
              <label htmlFor="info-size-slider">Size</label>
              <input
                id="info-size-slider"
                type="range"
                min={50}
                max={200}
                step={5}
                value={info.size_percent}
                onChange={(e) =>
                  onChangeInfo({ size_percent: Number(e.target.value) })
                }
                disabled={!info.enabled}
              />
              <span className="tp-size-value">{info.size_percent}%</span>
            </div>
            <FieldError message={fieldErrors?.['info.size_percent']} />
          </div>
        </div>
      </section>

      {/* Pattern Overlays (formerly Layers) */}
      <section className="tp-group">
        <GroupHeader
          title="Pattern Overlays"
          overrideGroupKey="layers"
          mode={mode}
          usingDefaults={getInherited('layers')}
          onToggleUseDefaults={onToggleUseDefaults}
        />
        <div
          className="tp-group-body tp-overlay-pills"
        >
          {[
            { key: 'panel_labels', label: 'Panel Labels' },
            { key: 'edge_labels', label: 'Edge Labels' },
            { key: 'circles', label: 'Circles' },
            { key: 'diagonals', label: 'Diagonals' },
            { key: 'crosshair', label: 'Crosshair' },
            { key: 'grid', label: 'Grid' },
          ].map((item) => {
            // Layer toggles that only apply to some styles are disabled on the others.
            const isProjectionStyle = style === 'projection' || style === 'projection_blend'
            const isLedStyle = style === 'led_color' || style === 'led_gray'
            const panelOff = mode === 'screen' && item.key === 'panel_labels' && isProjectionStyle
            const edgeOff = mode === 'screen' && item.key === 'edge_labels' && isLedStyle
            const disabled = panelOff || edgeOff
            const title = panelOff
              ? 'Only used on LED Color and LED Gray styles'
              : edgeOff
                ? 'Only used on Projection and Blended Projection styles'
                : undefined
            return (
              <span
                key={item.key}
                className={'tp-toggle-pill-wrap' + (disabled ? ' tp-toggle-pill-wrap-disabled' : '')}
                title={title}
              >
                <TogglePill
                  label={item.label}
                  checked={(layers as Record<string, boolean>)[item.key]}
                  onChange={(checked) =>
                    onChangeLayers({ [item.key]: checked } as Partial<PatternLayerSettings>)
                  }
                  disabled={disabled}
                  title={title}
                />
              </span>
            )
          })}
        </div>
      </section>

      {/* Horizontal line */}
      <section className="tp-group">
        <GroupHeader
          title="Horizontal Line"
          overrideGroupKey="horizontal_line"
          mode={mode}
          usingDefaults={getInherited('horizontal_line')}
          onToggleUseDefaults={onToggleUseDefaults}
          action={
            <ToggleSwitch
              label="Show horizontal line"
              checked={horizontalLine.enabled}
              onChange={(enabled) => onChangeHorizontalLine({ enabled })}
            />
          }
        />
        {horizontalLine.enabled && (
        <div
          className="tp-group-body"
        >

          {horizontalLine.enabled && (
            <>
              {/* Color */}
              <div className="tp-hline-color">
                <label htmlFor="hline-color-text">Color</label>
                <input
                  id="hline-color-text"
                  type="color"
                  value={normalizeColorInput(horizontalLine.color)}
                  onChange={(e) =>
                    onChangeHorizontalLine({ color: e.target.value })
                  }
                  aria-label="Horizontal line color picker"
                />
                <input
                  id="hline-color-hex"
                  type="text"
                  value={horizontalLine.color}
                  onChange={(e) =>
                    onChangeHorizontalLine({ color: e.target.value })
                  }
                  placeholder="#RRGGBB"
                  aria-label="Horizontal line hex code"
                />
                <div className="tp-swatch-row">
                  {HORIZONTAL_LINE_SWATCHES.map((swatch) => (
                    <button
                      key={swatch.color}
                      type="button"
                      className={`tp-swatch ${
                        horizontalLine.color.toLowerCase() === swatch.color
                          ? 'tp-swatch-active'
                          : ''
                      }`}
                      style={{ backgroundColor: swatch.color }}
                      onClick={() =>
                        onChangeHorizontalLine({ color: swatch.color })
                      }
                      aria-label={swatch.label}
                      title={swatch.label}
                    />
                  ))}
                </div>
                <FieldError message={fieldErrors?.['horizontal_line.color']} />
              </div>

              {/* Thickness */}
              <div className="tp-hline-thickness">
                <label htmlFor="hline-thickness-number">Thickness (px)</label>
                <DraftNumberInput
                    id="hline-thickness-number"
                    minValue={1}
                    value={horizontalLine.thickness_px}
                    onCommit={(rawValue) => onChangeHorizontalLine({
                      thickness_px: Number(rawValue),
                    })}
                  />
                <input
                  id="hline-thickness-slider"
                  type="range"
                  min={1}
                  max={64}
                  step={1}
                  value={Math.min(64, Math.max(1, horizontalLine.thickness_px))}
                  onChange={(e) =>
                    onChangeHorizontalLine({
                      thickness_px: Number(e.target.value),
                    })
                  }
                />
                <FieldError message={fieldErrors?.['horizontal_line.thickness_px']} />
              </div>

              {/* Vertical position */}
              <div className="tp-hline-ypos">
                <label htmlFor="hline-ypos-slider">Vertical position (%)</label>
                <input
                  id="hline-ypos-slider"
                  type="range"
                  min={0}
                  max={100}
                  step={0.5}
                  value={horizontalLine.y_percent}
                  onChange={(e) =>
                    onChangeHorizontalLine({
                      y_percent: Number(e.target.value),
                    })
                  }
                />
                <DraftNumberInput
                    id="hline-ypos-number"
                    minValue={0} step={0.5}
                    value={horizontalLine.y_percent}
                    onCommit={(rawValue) => onChangeHorizontalLine({
                      y_percent: Number(rawValue),
                    })}
                  />
                <FieldError message={fieldErrors?.['horizontal_line.y_percent']} />
              </div>

              {/* Layering */}
              <div
                className="tp-segmented-control"
                role="group"
                aria-label="Horizontal line layering"
              >
                <button
                  type="button"
                  aria-pressed={!horizontalLine.above_info_block}
                  className={`tp-segmented-btn${
                    !horizontalLine.above_info_block ? ' tp-segmented-btn-active' : ''
                  }`}
                  onClick={() =>
                    onChangeHorizontalLine({ above_info_block: false })
                  }
                >
                  Below info block
                </button>
                <button
                  type="button"
                  aria-pressed={horizontalLine.above_info_block}
                  className={`tp-segmented-btn${
                    horizontalLine.above_info_block ? ' tp-segmented-btn-active' : ''
                  }`}
                  onClick={() =>
                    onChangeHorizontalLine({ above_info_block: true })
                  }
                >
                  On top of info block
                </button>
              </div>
            </>
          )}
        </div>
        )}
      </section>

      {/* Style options */}
      {(mode === 'defaults' ||
        style === 'projection' ||
        style === 'projection_blend') && (
        <section className="tp-group">
          <GroupHeader
            title={mode === 'defaults' ? 'Projection Options' : style === 'projection_blend' ? 'Style Options: Blended Projection' : 'Style Options: Projection'}
            overrideGroupKey="projection"
            mode={mode}
            usingDefaults={getInherited('projection')}
            onToggleUseDefaults={onToggleUseDefaults}
          />
          <div
            className="tp-group-body"
          >
            <div className="tp-square-size-control">
              <label htmlFor="projection-square-size">Square size (px)</label>
              <DraftNumberInput
                id="projection-square-size"
                minValue={1}
                value={projection.square_px}
                onCommit={(rawValue) => onChangeProjection({ square_px: Number(rawValue) })}
              />
              <input
                id="projection-square-size-slider"
                type="range"
                min={20}
                max={400}
                step={1}
                aria-label="Square size slider"
                value={Math.min(400, Math.max(20, projection.square_px))}
                onChange={(e) => onChangeProjection({ square_px: Number(e.target.value) })}
              />
            </div>
            <FieldError message={fieldErrors?.['projection.square_px']} />
          </div>
        </section>
      )}

      {(mode === 'defaults' || style === 'led_gray') && (
        <section className="tp-group">
          <GroupHeader
            title={mode === 'defaults' ? 'LED Gray Options' : 'Style Options: LED Gray'}
            overrideGroupKey="led_gray"
            mode={mode}
            usingDefaults={getInherited('led_gray')}
            onToggleUseDefaults={onToggleUseDefaults}
          />
          <div
            className="tp-group-body"
          >
            {/* Color pickers */}
            {([
              { key: 'panel_color_1', label: 'Panel Color 1' },
              { key: 'panel_color_2', label: 'Panel Color 2' },
              { key: 'grid_color', label: 'Grid Color' },
              { key: 'text_color', label: 'Text Color' },
              { key: 'crosshair_color', label: 'Crosshair Color' },
            ] as const).map((item) => (
              <ColorInputGroup
                key={item.key}
                label={item.label}
                value={ledGray[item.key]}
                onChange={(value) =>
                  onChangeLedGray({ [item.key]: value } as Partial<PatternLedGraySettings>)
                }
                errorKey={`led_gray.${item.key}`}
              />
            ))}

            <div className="tp-led-number-row">
            {/* Grid line */}
            <div className="tp-led-grid-line">
              <label htmlFor="led-grid-line">Grid line (px)</label>
              <DraftNumberInput
                  id="led-grid-line"
                  minValue={1}
                  value={ledGray.grid_line_px}
                  onCommit={(rawValue) => onChangeLedGray({ grid_line_px: Number(rawValue) })}
                />
              <FieldError message={fieldErrors?.['led_gray.grid_line_px']} />
            </div>

            {/* Crosshair */}
            <div className="tp-led-crosshair">
              <label htmlFor="led-crosshair">Crosshair (px)</label>
              <DraftNumberInput
                  id="led-crosshair"
                  minValue={1}
                  value={ledGray.crosshair_px}
                  onCommit={(rawValue) => onChangeLedGray({ crosshair_px: Number(rawValue) })}
                />
              <FieldError message={fieldErrors?.['led_gray.crosshair_px']} />
            </div>

            {/* Crosshair length (optional) */}
            <div className="tp-led-crosshair-length">
              <label htmlFor="led-crosshair-length">Crosshair length (px)</label>
              <input
                id="led-crosshair-length"
                type="number"
                min={1}
                step={1}
                value={
                  ledGray.crosshair_length_px != null
                    ? String(ledGray.crosshair_length_px)
                    : ''
                }
                placeholder="Full span"
                onChange={(e) => {
                  const v = e.target.value.trim()
                  if (v === '') {
                    onChangeLedGray({ crosshair_length_px: null })
                  } else {
                    const num = Number(v)
                    if (!isNaN(num)) {
                      onChangeLedGray({ crosshair_length_px: num })
                    }
                  }
                }}
              />
              <FieldError message={fieldErrors?.['led_gray.crosshair_length_px']} />
            </div>
            </div>
          </div>
        </section>
      )}
    </>
  )
}
