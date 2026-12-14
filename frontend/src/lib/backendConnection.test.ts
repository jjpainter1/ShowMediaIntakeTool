import { describe, expect, it, vi } from 'vitest'
import { createBackendConnection } from './backendConnection'

class BackendAuthError extends Error {
  name = 'BackendAuthError'
}

async function settle() {
  for (let i = 0; i < 40; i += 1) {
    await Promise.resolve()
  }
}

describe('backend connection', () => {
  it('retries with backoff and connects once', async () => {
    vi.useFakeTimers()
    let calls = 0
    const delays: number[] = []
    const onConnected = vi.fn()
    const conn = createBackendConnection({
      probe: async () => {
        calls += 1
        if (calls < 4) {
          throw new Error('down')
        }
      },
      sleep: async (ms) => {
        delays.push(ms)
        await new Promise((resolve) => setTimeout(resolve, ms))
      },
      now: () => Date.now(),
      onConnected,
    })
    const seen: string[] = []
    conn.subscribe((state) => seen.push(state.status))
    conn.start()
    await vi.advanceTimersByTimeAsync(500)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(2000)
    await settle()
    expect(delays).toEqual([500, 1000, 2000])
    expect(conn.getState().status).toBe('connected')
    expect(onConnected).toHaveBeenCalledTimes(1)
    expect(seen[0]).toBe('connecting')
    conn.stop()
    vi.useRealTimers()
  })

  it('gives up after 45 seconds and retry starts the sequence over', async () => {
    let clock = 0
    const delays: number[] = []
    const conn = createBackendConnection({
      probe: async () => {
        throw new Error('down')
      },
      sleep: async (ms) => {
        delays.push(ms)
        clock += ms
      },
      now: () => clock,
    })
    conn.start()
    await settle()
    expect(conn.getState()).toMatchObject({ status: 'failed', kind: 'unreachable' })
    expect(clock).toBeGreaterThanOrEqual(45_000)
    expect(delays[0]).toBe(500)
    const beforeRetry = delays.length
    conn.retry()
    await Promise.resolve()
    expect(conn.getState().status).toBe('connecting')
    await settle()
    expect(delays[beforeRetry]).toBe(500)
    conn.stop()
  })

  it('recovers from a failed state on the quiet background probe', async () => {
    let clock = 0
    let allow = false
    let quietWaits = 0
    let releaseQuiet: () => void = () => {}
    const onReconnected = vi.fn()
    const conn = createBackendConnection({
      probe: async () => {
        if (!allow) {
          throw new Error('down')
        }
      },
      sleep: async (ms) => {
        if (ms === 10_000) {
          quietWaits += 1
          if (quietWaits > 1) {
            await new Promise<void>((resolve) => {
              releaseQuiet = () => {
                clock += ms
                resolve()
              }
            })
            return
          }
        }
        clock += ms
      },
      now: () => clock,
      onReconnected,
    })
    conn.start()
    await settle()
    expect(conn.getState().status).toBe('failed')
    expect(quietWaits).toBeGreaterThanOrEqual(1)
    allow = true
    releaseQuiet()
    await settle()
    expect(conn.getState().status).toBe('connected')
    expect(onReconnected).toHaveBeenCalledTimes(1)
    conn.stop()
  })

  it('treats a 401 as an auth failure and does not keep retrying', async () => {
    let calls = 0
    const conn = createBackendConnection({
      probe: async () => {
        calls += 1
        throw new BackendAuthError('mismatch')
      },
      sleep: async () => {
        throw new Error('auth failure must not sleep')
      },
      now: () => 0,
    })
    conn.start()
    await settle()
    expect(calls).toBe(1)
    expect(conn.getState()).toMatchObject({ status: 'failed', kind: 'auth' })
    conn.stop()
  })

  it('reconnects after a loss and fires onReconnected once', async () => {
    let calls = 0
    const onReconnected = vi.fn()
    const onConnected = vi.fn()
    const conn = createBackendConnection({
      probe: async () => {
        calls += 1
        if (calls === 2) {
          throw new Error('dropped')
        }
      },
      sleep: async () => {},
      now: () => 0,
      onConnected,
      onReconnected,
    })
    conn.start()
    await settle()
    expect(conn.getState().status).toBe('connected')
    conn.reportUnreachable()
    await settle()
    expect(conn.getState().status).toBe('connected')
    expect(onConnected).toHaveBeenCalledTimes(1)
    expect(onReconnected).toHaveBeenCalledTimes(1)
    conn.stop()
  })

  it('ignores a probe that was already in flight when retry is pressed', async () => {
    let releaseFirst: () => void = () => {}
    const gate = new Promise<void>((resolve) => {
      releaseFirst = resolve
    })
    let calls = 0
    const onConnected = vi.fn()
    const conn = createBackendConnection({
      probe: async () => {
        calls += 1
        if (calls === 1) {
          await gate
        }
      },
      sleep: async () => {},
      now: () => 0,
      onConnected,
    })
    conn.start()
    await settle()
    expect(calls).toBe(1)
    conn.retry()
    await settle()
    releaseFirst()
    await settle()
    expect(onConnected).toHaveBeenCalledTimes(1)
    expect(conn.getState().status).toBe('connected')
    conn.stop()
  })
})
