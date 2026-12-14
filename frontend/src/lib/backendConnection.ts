/**
 * Launch and reconnect timing. No React and no fetch — the caller injects probe, sleep, and now.
 */

export type ConnectionStatus = 'connecting' | 'connected' | 'reconnecting' | 'failed'

export type ConnectionState = {
  status: ConnectionStatus
  attempt: number
  kind?: 'unreachable' | 'auth'
}

export type BackendConnection = {
  start: () => void
  stop: () => void
  retry: () => void
  reportUnreachable: () => void
  reportAuthMismatch: () => void
  subscribe: (listener: (state: ConnectionState) => void) => () => void
  getState: () => ConnectionState
}

const BACKOFF_MS = [500, 1000, 2000, 3000]
const ATTEMPT_BUDGET_MS = 45_000
const QUIET_PROBE_MS = 10_000

function failureKind(err: unknown): 'auth' | 'unreachable' {
  if (err instanceof Error && err.name === 'BackendAuthError') {
    return 'auth'
  }
  if (err && typeof err === 'object' && 'status' in err && (err as { status?: number }).status === 401) {
    return 'auth'
  }
  return 'unreachable'
}

function delayFor(attemptIndex: number): number {
  return attemptIndex < BACKOFF_MS.length ? BACKOFF_MS[attemptIndex] : 5000
}

export function createBackendConnection(options: {
  probe: () => Promise<void>
  sleep: (ms: number) => Promise<void>
  now: () => number
  onConnected?: () => void
  onReconnected?: () => void
}): BackendConnection {
  let generation = 0
  let state: ConnectionState = { status: 'connecting', attempt: 0 }
  const listeners = new Set<(next: ConnectionState) => void>()

  function emit(next: ConnectionState) {
    state = next
    for (const listener of listeners) {
      listener(next)
    }
  }

  async function quietProbe(gen: number) {
    while (gen === generation && state.status === 'failed' && state.kind === 'unreachable') {
      await options.sleep(QUIET_PROBE_MS)
      if (gen !== generation || state.status !== 'failed') {
        return
      }
      try {
        await options.probe()
      } catch (err) {
        if (gen !== generation) {
          return
        }
        if (failureKind(err) === 'auth') {
          emit({ status: 'failed', kind: 'auth', attempt: state.attempt })
          return
        }
        continue
      }
      if (gen !== generation) {
        return
      }
      emit({ status: 'connected', attempt: state.attempt })
      options.onReconnected?.()
      return
    }
  }

  async function loop(gen: number, mode: 'connect' | 'reconnect') {
    const started = options.now()
    let attemptIndex = 0
    emit({
      status: mode === 'connect' ? 'connecting' : 'reconnecting',
      attempt: 1,
    })
    while (gen === generation) {
      try {
        await options.probe()
      } catch (err) {
        if (gen !== generation) {
          return
        }
        if (failureKind(err) === 'auth') {
          emit({ status: 'failed', kind: 'auth', attempt: attemptIndex + 1 })
          return
        }
        const delay = delayFor(attemptIndex)
        attemptIndex += 1
        if (options.now() - started >= ATTEMPT_BUDGET_MS) {
          emit({ status: 'failed', kind: 'unreachable', attempt: attemptIndex })
          void quietProbe(gen)
          return
        }
        emit({
          status: mode === 'connect' ? 'connecting' : 'reconnecting',
          attempt: attemptIndex + 1,
        })
        await options.sleep(delay)
        if (gen !== generation) {
          return
        }
        if (options.now() - started >= ATTEMPT_BUDGET_MS) {
          emit({ status: 'failed', kind: 'unreachable', attempt: attemptIndex })
          void quietProbe(gen)
          return
        }
        continue
      }
      if (gen !== generation) {
        return
      }
      emit({ status: 'connected', attempt: attemptIndex + 1 })
      if (mode === 'reconnect') {
        options.onReconnected?.()
      } else {
        options.onConnected?.()
      }
      return
    }
  }

  function begin(mode: 'connect' | 'reconnect') {
    generation += 1
    void loop(generation, mode)
  }

  return {
    start() {
      begin('connect')
    },
    stop() {
      generation += 1
    },
    retry() {
      begin('connect')
    },
    reportUnreachable() {
      if (state.status !== 'connected') {
        return
      }
      begin('reconnect')
    },
    reportAuthMismatch() {
      if (state.status === 'failed' && state.kind === 'auth') {
        return
      }
      generation += 1
      emit({ status: 'failed', kind: 'auth', attempt: state.attempt || 1 })
    },
    subscribe(listener) {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
    getState() {
      return state
    },
  }
}

let active: BackendConnection | null = null

export function setActiveConnection(connection: BackendConnection | null) {
  active = connection
}

/** Called from API helpers when a request fails because the backend is gone. */
export function notifyBackendUnreachable() {
  active?.reportUnreachable()
}

export function notifyBackendAuthMismatch() {
  active?.reportAuthMismatch()
}
