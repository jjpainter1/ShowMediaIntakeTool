import { useEffect, useRef, useState, type InputHTMLAttributes } from 'react'

type DraftNumberInputProps = Omit<
  InputHTMLAttributes<HTMLInputElement>,
  'value' | 'onChange' | 'type'
> & {
  value: number
  /** Called with a parsed whole number while typing, and on blur when valid. */
  onCommit: (value: number) => void
  /** Smallest accepted value (default 1). */
  minValue?: number
}

/**
 * Number input that keeps its own text while the user types, so the field can
 * be cleared and retyped (for example 1 -> 10 -> 100) without being snapped
 * back or rejected mid-type. The draft resyncs when the committed value changes
 * from outside (another screen selected, defaults reset, slider moved).
 */
export function DraftNumberInput({ value, onCommit, minValue = 1, ...rest }: DraftNumberInputProps) {
  const [draft, setDraft] = useState(String(value))
  const lastCommitted = useRef(value)

  useEffect(() => {
    if (value !== lastCommitted.current) {
      lastCommitted.current = value
      setDraft(String(value))
    }
  }, [value])

  function commit(n: number) {
    lastCommitted.current = n
    if (n !== value) onCommit(n)
  }

  const allowDecimals = rest.step !== undefined && Number(rest.step) < 1

  return (
    <input
      {...rest}
      type="number"
      step={rest.step ?? 1}
      value={draft}
      onChange={(e) => {
        const raw = e.target.value
        setDraft(raw)
        if (raw.trim() === '') return
        const n = Number(raw)
        const wholeOk = allowDecimals || Number.isInteger(n)
        if (Number.isFinite(n) && wholeOk && n >= minValue) commit(n)
      }}
      onBlur={(e) => {
        const raw = draft.trim()
        const n = Number(raw)
        if (raw !== '' && Number.isFinite(n)) {
          const rounded = Math.max(minValue, allowDecimals ? Math.round(n * 2) / 2 : Math.round(n))
          commit(rounded)
          setDraft(String(rounded))
        } else {
          setDraft(String(lastCommitted.current))
        }
        rest.onBlur?.(e)
      }}
    />
  )
}
