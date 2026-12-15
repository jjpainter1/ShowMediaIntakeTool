import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { describeApiError, validateScreenList, type ShowConfigData } from '../../lib/api'
import { screenCheckFromResult, type ScreenCheck } from './screenIssues'

export const SCREEN_CHECK_DELAY_MS = 300

/** Ask the backend to check the screen list a moment after typing stops.

Only the newest answer is kept, so a slow reply for an older list cannot
overwrite a newer one. checkNow() skips the wait, for Save.
*/
export function useScreenCheck(
  screens: ShowConfigData['screens'] | null,
  intakeMode: string,
  rowKeys: readonly string[] = [],
): { check: ScreenCheck; checkNow: () => Promise<ScreenCheck> } {
  const [check, setCheck] = useState<ScreenCheck>({ state: 'idle' })
  const sequence = useRef(0)
  const latest = useRef({ screens, intakeMode, rowKeys })
  useLayoutEffect(() => {
    latest.current = { screens, intakeMode, rowKeys }
  }, [screens, intakeMode, rowKeys])
  const key = screens === null ? null : JSON.stringify([screens, intakeMode])

  const run = useCallback(async (): Promise<ScreenCheck> => {
    const { screens: current, intakeMode: mode, rowKeys: keysAtSend } = latest.current
    if (current === null) {
      return { state: 'idle' }
    }
    const mine = ++sequence.current
    setCheck((previous) => (previous.state === 'done' ? previous : { state: 'checking' }))
    let next: ScreenCheck
    try {
      const result = await validateScreenList({ screens: current, intake_mode: mode })
      next = {
        ...screenCheckFromResult(
          result,
          current.map((screen) => screen.id),
        ),
        rowKeys: [...keysAtSend],
      }
    } catch (err) {
      next = {
        state: 'unavailable',
        message: `Couldn't check the screen list: ${describeApiError(err)}`,
      }
    }
    if (mine === sequence.current) {
      setCheck(next)
    }
    return next
  }, [])

  useEffect(() => {
    if (key === null) {
      return
    }
    const timer = window.setTimeout(() => {
      void run()
    }, SCREEN_CHECK_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [key, run])

  return { check, checkNow: run }
}
