import { useState } from 'react'
import type { RecentShow } from '../lib/api'
import { formatRelativeTime } from '../lib/time'

export type LaunchConnection = 'connecting' | 'failed-unreachable' | 'failed-auth' | 'connected'

type LaunchScreenProps = {
  recentShows: RecentShow[]
  loading: boolean
  error: string | null
  connection: LaunchConnection
  onRetry: () => void
  onSelectShow: (path: string) => void
  onBrowse: () => void
  onNewShow: () => void
}

const LOG_LOCATION =
  '%LOCALAPPDATA%\\ShowMediaIntakeTool\\logs\\smit.log\nbackend.log in the install folder'

export function LaunchScreen({
  recentShows,
  loading,
  error,
  connection,
  onRetry,
  onSelectShow,
  onBrowse,
  onNewShow,
}: LaunchScreenProps) {
  const [copied, setCopied] = useState(false)
  const waiting = connection !== 'connected'
  const waitTitle = 'Waiting for the backend'

  async function copyLogLocation() {
    try {
      await navigator.clipboard.writeText(LOG_LOCATION)
      setCopied(true)
    } catch (err) {
      console.debug(err)
      setCopied(false)
    }
  }

  async function openLogFolder() {
    try {
      const { invoke } = await import('@tauri-apps/api/core')
      await invoke('open_log_folder')
    } catch (err) {
      console.debug(err)
    }
  }

  return (
    <div className="launch-screen">
      <div className="launch-inner">
        <header className="launch-header">
          <h1>Show Media Intake Tool</h1>
          <p className="launch-subtitle">v2.2.1 · by JJ Painter</p>
        </header>

        {connection === 'connected' && error && (
          <div className="banner banner-error" role="alert">
            {error}
          </div>
        )}

        <section className="recent-panel">
          <h2 className="section-label">RECENT SHOWS</h2>
          {connection === 'connecting' && (
            <div className="launch-connecting" role="status">
              <span className="launch-spinner" aria-hidden />
              <div>
                <p>Connecting to the backend…</p>
                <p className="launch-slow">Still starting up — this can take a little while on first launch.</p>
              </div>
            </div>
          )}
          {connection === 'failed-unreachable' && (
            <div className="launch-panel-warn" role="alert">
              <p className="launch-panel-title">Can't reach the Show Media Intake backend</p>
              <p>
                The app started but its helper process isn't answering. Close this window and open the
                app from its desktop shortcut. If you're developing, start the backend
                (scripts\start-backend.ps1). It will connect on its own as soon as it's running.
              </p>
              <p className="launch-log-path">{LOG_LOCATION}</p>
              <div className="launch-panel-actions">
                <button type="button" className="btn-primary" onClick={onRetry}>
                  Retry
                </button>
                <button type="button" className="btn-secondary" onClick={() => void copyLogLocation()}>
                  {copied ? 'Copied' : 'Copy log location'}
                </button>
                <button type="button" className="btn-secondary" onClick={() => void openLogFolder()}>
                  Open log folder
                </button>
              </div>
            </div>
          )}
          {connection === 'failed-auth' && (
            <div className="launch-panel-warn" role="alert">
              <p className="launch-panel-title">The app and its backend no longer match</p>
              <p>Close every Show Media Intake window and open the app again.</p>
              <div className="launch-panel-actions">
                <button type="button" className="btn-primary" onClick={onRetry}>
                  Retry
                </button>
              </div>
            </div>
          )}
          {connection === 'connected' && loading && (
            <p className="empty-state">Loading recent shows…</p>
          )}
          {connection === 'connected' && !loading && recentShows.length === 0 && (
            <p className="empty-state">No recent shows. Browse for one or create new.</p>
          )}
          {connection === 'connected' && !loading && recentShows.length > 0 && (
            <ul className="recent-rows">
              {recentShows.map((show) => (
                <li key={show.path}>
                  <button
                    type="button"
                    className="recent-row"
                    onClick={() => onSelectShow(show.path)}
                  >
                    <div className="recent-row-main">
                      <strong>{show.show_name}</strong>
                      <span className="recent-path">{show.path}</span>
                    </div>
                    <span className="recent-time">{formatRelativeTime(show.last_used)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <div className="launch-actions">
          <button
            type="button"
            className="btn-primary btn-large"
            onClick={onBrowse}
            disabled={waiting}
            title={waiting ? waitTitle : undefined}
          >
            Browse for Show Folder
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={onNewShow}
            disabled={waiting}
            title={waiting ? waitTitle : undefined}
          >
            + New Show
          </button>
        </div>
      </div>
    </div>
  )
}
