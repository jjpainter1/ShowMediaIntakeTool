import { useState } from 'react'
import {
  describeApiError,
  planTestPatterns,
  uploadTestPatternPng,
  type ShowConfigData,
  type TestPatternOnExists,
  type TestPatternPlanResult,
  type TestPatternSettings,
} from '../../lib/api'
import {
  renderPatternPngOffThread,
  resolvedScreenToPatternSettings,
} from '../../lib/testPatternExport'

export type UseTestPatternExportArgs = {
  showPath?: string
  showName?: string
  screens: ShowConfigData['screens']
  testPatterns?: TestPatternSettings
}

export type ExportFeedback =
  | { kind: 'error'; message: string; details?: string[] }
  | {
      kind: 'success'
      exported: number
      skipped: number
      failed: string[]
      folder: string
    }

export function useTestPatternExport({
  showPath,
  showName,
  screens,
  testPatterns,
}: UseTestPatternExportArgs) {
  const [running, setRunning] = useState(false)
  const [progressLabel, setProgressLabel] = useState<string | null>(null)
  const [pendingFiles, setPendingFiles] = useState<string[] | null>(null)
  const [feedback, setFeedback] = useState<ExportFeedback | null>(null)

  async function executeWithMode(onExists: TestPatternOnExists) {
    if (!showPath) return
    setRunning(true)
    setFeedback(null)
    setProgressLabel('Planning test patterns…')

    try {
      const plan: TestPatternPlanResult = await planTestPatterns({
        path: showPath,
        show_name: showName ?? '',
        screens,
        test_patterns: testPatterns,
        on_exists: onExists,
      })

      if (plan.needs_decision) {
        setPendingFiles(plan.existing_files)
        return
      }

      const writable = plan.items.filter(
        (item) => item.action === 'write' || item.action === 'replace' || item.action === 'version',
      )
      const skipped = plan.items.filter((item) => item.action === 'skip').length
      const planErrors = plan.errors.map((e) => e.message)

      if (!plan.plan_id || writable.length === 0) {
        if (planErrors.length > 0) {
          setFeedback({
            kind: 'error',
            message: planErrors[0],
            details: planErrors.length > 1 ? planErrors.slice(1) : undefined,
          })
        } else if (skipped > 0) {
          setFeedback({
            kind: 'success',
            exported: 0,
            skipped,
            failed: [],
            folder: plan.folder,
          })
        } else {
          setFeedback({
            kind: 'error',
            message: 'No screens were ready to export.',
          })
        }
        return
      }

      let exported = 0
      const failed: string[] = [...planErrors]

      for (let i = 0; i < writable.length; i++) {
        const item = writable[i]
        setProgressLabel(`Exporting ${i + 1} of ${writable.length}…`)
        try {
          const settings = resolvedScreenToPatternSettings(item.resolved)
          const blob = await renderPatternPngOffThread(settings)
          await uploadTestPatternPng(plan.plan_id, item.index, blob)
          exported += 1
        } catch (err) {
          const msg = err instanceof Error ? err.message : describeApiError(err)
          failed.push(`${item.screen_id}: ${msg}`)
        }
      }

      if (exported === 0 && failed.length > 0) {
        setFeedback({
          kind: 'error',
          message: failed[0],
          details: failed.length > 1 ? failed.slice(1) : undefined,
        })
      } else {
        setFeedback({
          kind: 'success',
          exported,
          skipped,
          failed,
          folder: plan.folder,
        })
      }
    } catch (err) {
      setFeedback({
        kind: 'error',
        message: describeApiError(err),
      })
    } finally {
      setRunning(false)
      setProgressLabel(null)
    }
  }

  function startExport() {
    void executeWithMode('ask')
  }

  function confirmDecision(mode: 'replace' | 'skip') {
    setPendingFiles(null)
    void executeWithMode(mode)
  }

  function cancelDecision() {
    setPendingFiles(null)
  }

  function clearFeedback() {
    setFeedback(null)
  }

  return {
    running,
    progressLabel,
    pendingFiles,
    feedback,
    startExport,
    confirmDecision,
    cancelDecision,
    clearFeedback,
  }
}
