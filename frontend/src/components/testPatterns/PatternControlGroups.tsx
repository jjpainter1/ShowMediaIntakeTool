import type { PatternHorizontalLineSettings, PatternInfoSettings, PatternLayerSettings, PatternLedGraySettings, PatternStyle } from '../../lib/api'
import { HORIZONTAL_LINE_SWATCHES, type OverrideGroupKey } from './testPatternState'

type PatternControlGroupsProps = {
  mode: 'screen' | 'defaults'
  style?: PatternStyle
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
    <span className="tp-switch-thumb" />
    <span className="tp-switch-label">{label}</span>
  </button>
)

const GroupHeader = ({
  title,
  overrideGroupKey,
  mode,
  usingDefaults,
  onToggleUseDefaults,
}: {
  title: string
  overrideGroupKey?: OverrideGroupKey
  mode: 'screen' | 'defaults'
  usingDefaults?: boolean
  onToggleUseDefaults?: (group: OverrideGroupKey, useDefaults: boolean) => void
}) => (
  <div className="tp-group-header">
    <h3>{title}</h3>
    {mode === 'screen' && overrideGroupKey && (
      <ToggleSwitch
        label="Use show defaults"
        checked={Boolean(usingDefaults)}
        onChange={(useDefaults) => onToggleUseDefaults?.(overrideGroupKey, useDefaults)}
      />
    )}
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
  }: {
    label: string
    checked: boolean
    onChange: (checked: boolean) => void
    disabled?: boolean
  }) => (
    <button
      type="button"
      role="checkbox"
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
      <FieldError message={fieldErrors?.[errorKey]} />
    </div>
  )

  return (
    <>
      {/* Info block */}
      <section className="tp-group">
        <GroupHeader
          title="Info block"
          overrideGroupKey="info"
          mode={mode}
          usingDefaults={getInherited('info')}
          onToggleUseDefaults={onToggleUseDefaults}
        />
        <div
          className={`tp-group-body ${
            getInherited('info') ? 'tp-group-inherited' : ''
          }`}
        >
          <ToggleSwitch
            label="Show info block"
            checked={info.enabled}
            disabled={getInherited('info')}
            onChange={(enabled) => onChangeInfo({ enabled })}
          />
          <div
            className={`tp-info-details${
              !info.enabled ? ' tp-dimmed' : ''
            }`}
          >
            {/* 7 info line toggles */}
            {([
              { key: 'project_name', label: 'Project name' },
              { key: 'screen_id', label: 'Screen ID' },
              { key: 'display_name', label: 'Display name' },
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
                disabled={!info.enabled || getInherited('info')}
              />
            ))}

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
                disabled={!info.enabled || getInherited('info')}
              />
              <span className="tp-size-value">{info.size_percent}%</span>
            </div>
            <FieldError message={fieldErrors?.['info.size_percent']} />
          </div>
        </div>
      </section>

      {/* Layers */}
      <section className="tp-group">
        <GroupHeader
          title="Layers"
          overrideGroupKey="layers"
          mode={mode}
          usingDefaults={getInherited('layers')}
          onToggleUseDefaults={onToggleUseDefaults}
        />
        <div
          className={`tp-group-body ${
            getInherited('layers') ? 'tp-group-inherited' : ''
          }`}
        >
          {[
            { key: 'panel_labels', label: 'Panel labels' },
            { key: 'edge_labels', label: 'Edge labels' },
            { key: 'circles', label: 'Circles' },
            { key: 'diagonals', label: 'Diagonals' },
            { key: 'crosshair', label: 'Crosshair' },
            { key: 'grid', label: 'Grid' },
          ].map((item) => (
            <TogglePill
              key={item.key}
              label={item.label}
              checked={(layers as Record<string, boolean>)[item.key]}
              onChange={(checked) =>
                onChangeLayers({ [item.key]: checked } as Partial<PatternLayerSettings>)
              }
              disabled={getInherited('layers')}
            />
          ))}
        </div>
      </section>

      {/* Horizontal line */}
      <section className="tp-group">
        <GroupHeader
          title="Horizontal line"
          overrideGroupKey="horizontal_line"
          mode={mode}
          usingDefaults={getInherited('horizontal_line')}
          onToggleUseDefaults={onToggleUseDefaults}
        />
        <div
          className={`tp-group-body ${
            getInherited('horizontal_line') ? 'tp-group-inherited' : ''
          }`}
        >
          <ToggleSwitch
            label="Show horizontal line"
            checked={horizontalLine.enabled}
            disabled={getInherited('horizontal_line')}
            onChange={(enabled) => onChangeHorizontalLine({ enabled })}
          />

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
                  disabled={getInherited('horizontal_line')}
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
                  disabled={getInherited('horizontal_line')}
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
                      disabled={getInherited('horizontal_line')}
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
                <input
                  id="hline-thickness-number"
                  type="number"
                  min={1}
                  max={4096}
                  step={1}
                  value={horizontalLine.thickness_px}
                  onChange={(e) =>
                    onChangeHorizontalLine({
                      thickness_px: Number(e.target.value),
                    })
                  }
                  disabled={getInherited('horizontal_line')}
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
                  disabled={getInherited('horizontal_line')}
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
                  disabled={getInherited('horizontal_line')}
                />
                <input
                  id="hline-ypos-number"
                  type="number"
                  min={0}
                  max={100}
                  step={0.5}
                  value={horizontalLine.y_percent}
                  onChange={(e) =>
                    onChangeHorizontalLine({
                      y_percent: Number(e.target.value),
                    })
                  }
                  disabled={getInherited('horizontal_line')}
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
                  disabled={getInherited('horizontal_line')}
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
                  disabled={getInherited('horizontal_line')}
                >
                  On top of info block
                </button>
              </div>
            </>
          )}
        </div>
      </section>

      {/* Style options */}
      {(mode === 'defaults' ||
        style === 'projection' ||
        style === 'projection_blend') && (
        <section className="tp-group">
          <GroupHeader
            title={mode === 'defaults' ? 'Projection options' : 'Style options — Projection'}
            overrideGroupKey="projection"
            mode={mode}
          />
          <div
            className={`tp-group-body ${
              getInherited('projection') ? 'tp-group-inherited' : ''
            }`}
          >
            <label htmlFor="projection-square-size">Square size (px)</label>
            <input
              id="projection-square-size"
              type="number"
              min={1}
              step={1}
              value={projection.square_px}
              onChange={(e) =>
                onChangeProjection({ square_px: Number(e.target.value) })
              }
              disabled={getInherited('projection')}
            />
            <FieldError message={fieldErrors?.['projection.square_px']} />
          </div>
        </section>
      )}

      {(mode === 'defaults' || style === 'led_gray') && (
        <section className="tp-group">
          <GroupHeader
            title={mode === 'defaults' ? 'LED gray options' : 'Style options — LED gray'}
            overrideGroupKey="led_gray"
            mode={mode}
          />
          <div
            className={`tp-group-body ${
              getInherited('led_gray') ? 'tp-group-inherited' : ''
            }`}
          >
            {/* Color pickers */}
            {([
              { key: 'panel_color_1', label: 'Panel colour 1' },
              { key: 'panel_color_2', label: 'Panel colour 2' },
              { key: 'grid_color', label: 'Grid colour' },
              { key: 'text_color', label: 'Text colour' },
              { key: 'crosshair_color', label: 'Crosshair colour' },
            ] as const).map((item) => (
              <ColorInputGroup
                key={item.key}
                label={item.label}
                value={ledGray[item.key]}
                onChange={(value) =>
                  onChangeLedGray({ [item.key]: value } as Partial<PatternLedGraySettings>)
                }
                errorKey={`led_gray.${item.key}`}
                disabled={getInherited('led_gray')}
              />
            ))}

            {/* Grid line */}
            <div className="tp-led-grid-line">
              <label htmlFor="led-grid-line">Grid line (px)</label>
              <input
                id="led-grid-line"
                type="number"
                min={1}
                step={1}
                value={ledGray.grid_line_px}
                onChange={(e) =>
                  onChangeLedGray({ grid_line_px: Number(e.target.value) })
                }
                disabled={getInherited('led_gray')}
              />
              <FieldError message={fieldErrors?.['led_gray.grid_line_px']} />
            </div>

            {/* Crosshair */}
            <div className="tp-led-crosshair">
              <label htmlFor="led-crosshair">Crosshair (px)</label>
              <input
                id="led-crosshair"
                type="number"
                min={1}
                step={1}
                value={ledGray.crosshair_px}
                onChange={(e) =>
                  onChangeLedGray({ crosshair_px: Number(e.target.value) })
                }
                disabled={getInherited('led_gray')}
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
                disabled={getInherited('led_gray')}
              />
              <FieldError message={fieldErrors?.['led_gray.crosshair_length_px']} />
            </div>
          </div>
        </section>
      )}
    </>
  )
}
