import { describe, expect, it } from 'vitest'
import {
  ApiError,
  BackendAuthError,
  describeApiError,
  IntakeWebSocketError,
  shouldFallbackToHttp,
} from './api'

const FORBIDDEN = /bad gateway|failed to fetch|not found|econnrefused|\b502\b|\b503\b|\b504\b|\b401\b/i

function assertPlain(text: string) {
  expect(text).not.toMatch(FORBIDDEN)
  expect(text.length).toBeGreaterThan(10)
}

describe('describeApiError', () => {
  it('hides raw network and status text', () => {
    assertPlain(describeApiError(new TypeError('Failed to fetch')))
    assertPlain(describeApiError(new ApiError('Bad Gateway', 502)))
    assertPlain(describeApiError(new ApiError('Service Unavailable', 503)))
    assertPlain(describeApiError(new ApiError('Gateway Timeout', 504)))
    assertPlain(describeApiError(new ApiError('Not Found', 404)))
    assertPlain(describeApiError(new ApiError('The backend sent an empty response.', 500)))
    assertPlain(describeApiError(new BackendAuthError()))
  })

  it('shows a spec-generation sentence from a 400', () => {
    const sentence = 'Add at least one screen in Config before generating the delivery spec.'
    expect(describeApiError(new ApiError(sentence, 400))).toBe(sentence)
  })

  it('keeps the copy-loss and expired-scan sentences', () => {
    const lost = describeApiError(
      new IntakeWebSocketError(
        'Connection to the backend was lost while copying. Files already finished are safe; the file in progress was not completed. Restart the app, scan the same folder again, and proceed to finish the delivery.',
        { started: true },
      ),
    )
    expect(lost).toContain('Files already finished are safe')
    const expired = describeApiError(new ApiError('gone', 409, 'scan_expired'))
    expect(expired).toContain('Run the scan again')
  })

  it('does not retry a copy the server already started', () => {
    expect(shouldFallbackToHttp(true)).toBe(false)
    expect(shouldFallbackToHttp(false)).toBe(true)
  })
})
