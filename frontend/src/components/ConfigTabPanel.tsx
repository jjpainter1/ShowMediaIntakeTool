import type { ReactNode } from 'react'

type ConfigTabPanelProps = {
  active: boolean
  className: string
  label: string
  children: ReactNode
}

/** A Config tab that stays mounted while another tab is shown.

The screens tab keeps its undo and drag state when the operator looks at
another tab. Class rules such as display: grid beat the hidden attribute, so
an inactive panel also gets display: none inline.
*/
export function ConfigTabPanel({ active, className, label, children }: ConfigTabPanelProps) {
  return (
    <div
      className={className}
      role="tabpanel"
      aria-label={label}
      hidden={!active}
      style={active ? undefined : { display: 'none' }}
    >
      {children}
    </div>
  )
}
