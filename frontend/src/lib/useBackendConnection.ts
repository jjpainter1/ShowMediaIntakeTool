import { useEffect, useRef, useState } from 'react'
import { fetchHealth, resolveBackend } from './api'
import {
  createBackendConnection,
  setActiveConnection,
  type BackendConnection,
  type ConnectionState,
} from './backendConnection'

export function useBackendConnection(handlers: {
  onConnected: () => void
  onReconnected: () => void
}) {
  const [state, setState] = useState<ConnectionState>({ status: 'connecting', attempt: 0 })
  const handlersRef = useRef(handlers)
  const connectionRef = useRef<BackendConnection | null>(null)

  useEffect(() => {
    handlersRef.current = handlers
  })

  useEffect(() => {
    const conn = createBackendConnection({
      probe: async () => {
        await resolveBackend({ force: true })
        const health = await fetchHealth()
        if (health.app !== 'ShowMediaIntakeTool') {
          const mismatch = new Error(
            'The app and its backend no longer match. Close every Show Media Intake window and open the app again.',
          )
          mismatch.name = 'BackendAuthError'
          throw mismatch
        }
      },
      sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
      now: () => Date.now(),
      onConnected: () => handlersRef.current.onConnected(),
      onReconnected: () => handlersRef.current.onReconnected(),
    })
    connectionRef.current = conn
    setActiveConnection(conn)
    const unsubscribe = conn.subscribe((next) => {
      queueMicrotask(() => setState(next))
    })
    conn.start()
    return () => {
      unsubscribe()
      conn.stop()
      setActiveConnection(null)
      connectionRef.current = null
    }
  }, [])

  return {
    state,
    retry: () => connectionRef.current?.retry(),
  }
}
