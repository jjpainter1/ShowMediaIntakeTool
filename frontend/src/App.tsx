import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ApiError,
  createShow,
  describeApiError,
  fetchDashboard,
  fetchHealth,
  fetchRecentShows,
  formatDashboardError,
  loadShow,
  migrateShow,
  type DashboardSnapshot,
  type RecentShow,
  type DashboardViewMode,
  type ShowSummary,
} from './lib/api'
import { useBackendConnection } from './lib/useBackendConnection'
import { pickFolder } from './lib/folderPicker'
import { Banner } from './components/Banner'
import { MigrationModal } from './components/MigrationModal'
import { NewShowModal } from './components/NewShowModal'
import { LaunchScreen } from './screens/LaunchScreen'
import { DashboardView } from './screens/DashboardView'
import { ConfigView } from './screens/ConfigView'
import { IntakeView } from './screens/IntakeView'
import { SpecView } from './screens/SpecView'
import { ShowLayout, type ShowView } from './screens/ShowLayout'
import './App.css'

type AppMode = 'launch' | 'show'

const DEFAULT_PARENT = 'D:\\Shows'

function App() {
  const [mode, setMode] = useState<AppMode>('launch')
  const [recentShows, setRecentShows] = useState<RecentShow[]>([])
  const [launchLoading, setLaunchLoading] = useState(true)
  const [actionLoading, setActionLoading] = useState(false)
  const [launchError, setLaunchError] = useState<string | null>(null)

  const [loadedShow, setLoadedShow] = useState<ShowSummary | null>(null)
  const [activeView, setActiveView] = useState<ShowView>('dashboard')
  const [dashboard, setDashboard] = useState<DashboardSnapshot | null>(null)
  const [dashboardLoading, setDashboardLoading] = useState(false)
  const [dashboardError, setDashboardError] = useState<string | null>(null)

  const [migrationPath, setMigrationPath] = useState<string | null>(null)
  const [showNewShowModal, setShowNewShowModal] = useState(false)
  const [dashboardViewPref, setDashboardViewPref] = useState<DashboardViewMode | null>(null)
  const [intakeBusy, setIntakeBusy] = useState(false)
  const [configDirty, setConfigDirty] = useState(false)
  const [reconnectedNote, setReconnectedNote] = useState(false)
  const loadedShowRef = useRef<ShowSummary | null>(null)
  useEffect(() => {
    loadedShowRef.current = loadedShow
  }, [loadedShow])

  const refreshRecent = useCallback(async () => {
    const shows = await fetchRecentShows()
    setRecentShows(shows)
  }, [])

  const refreshDashboard = useCallback(async (path: string) => {
    setDashboardLoading(true)
    setDashboardError(null)
    try {
      const data = await fetchDashboard(path)
      setDashboard(data)
    } catch (err) {
      setDashboardError(formatDashboardError(err))
    } finally {
      setDashboardLoading(false)
    }
  }, [])

  const openShow = useCallback(
    async (summary: ShowSummary, initialView: ShowView = 'dashboard') => {
      setLoadedShow(summary)
      setActiveView(initialView)
      setConfigDirty(false)
      setMode('show')
      setLaunchError(null)
      const shows = await fetchRecentShows()
      setRecentShows(shows)
      const recent = shows.find((s) => s.path === summary.path)
      const pref = recent?.dashboard_view
      setDashboardViewPref(
        pref === 'cards' || pref === 'compact' ? pref : null,
      )
      await refreshDashboard(summary.path)
    },
    [refreshDashboard],
  )

  const tryLoadShow = useCallback(
    async (path: string) => {
      setActionLoading(true)
      setLaunchError(null)
      try {
        const summary = await loadShow(path)
        await openShow(summary)
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          setMigrationPath(path)
        } else {
          setLaunchError(describeApiError(err))
        }
      } finally {
        setActionLoading(false)
      }
    },
    [openShow],
  )

  const loadLaunchData = useCallback(async () => {
    setLaunchLoading(true)
    try {
      const [health, shows] = await Promise.all([fetchHealth(), fetchRecentShows()])
      setRecentShows(shows)
      if (health.phase !== undefined && health.phase < 5) {
        setLaunchError(
          'The backend is older than this app. Close the app and open it again from the shortcut.',
        )
      } else {
        setLaunchError(null)
      }
    } catch (err) {
      setLaunchError(describeApiError(err))
    } finally {
      setLaunchLoading(false)
    }
  }, [])

  const { state: connectionState, retry: retryConnection } = useBackendConnection({
    onConnected: () => {
      void loadLaunchData()
    },
    onReconnected: () => {
      setReconnectedNote(true)
      window.setTimeout(() => setReconnectedNote(false), 3000)
      void loadLaunchData()
      const open = loadedShowRef.current
      if (open) {
        void refreshDashboard(open.path)
      }
    },
  })

  async function handleBrowse() {
    const selected = await pickFolder()
    if (!selected) {
      return
    }
    await tryLoadShow(selected)
  }

  async function handleMigrate() {
    if (!migrationPath) {
      return
    }
    setActionLoading(true)
    setLaunchError(null)
    try {
      await migrateShow(migrationPath)
      const summary = await loadShow(migrationPath)
      setMigrationPath(null)
      await openShow(summary)
    } catch (err) {
      setLaunchError(describeApiError(err))
    } finally {
      setActionLoading(false)
    }
  }

  async function handleCreateShow(
    parentPath: string,
    showName: string,
    showDate: string,
    folderName: string | null,
  ) {
    setActionLoading(true)
    setLaunchError(null)
    try {
      const summary = await createShow(parentPath, showName, showDate, folderName)
      setShowNewShowModal(false)
      await openShow(summary, 'config')
    } catch (err) {
      setLaunchError(describeApiError(err))
    } finally {
      setActionLoading(false)
    }
  }

  function handleSwitchShow() {
    if (configDirty && !window.confirm('You have unsaved config changes. Discard them?')) {
      return
    }
    setMode('launch')
    setLoadedShow(null)
    setDashboard(null)
    setDashboardError(null)
    setActiveView('dashboard')
    setConfigDirty(false)
    void refreshRecent()
  }

  function handleNavigate(view: ShowView) {
    if (configDirty && activeView === 'config' && view !== 'config') {
      if (!window.confirm('You have unsaved config changes. Discard them?')) {
        return
      }
      setConfigDirty(false)
    }
    setActiveView(view)
  }

  const connectionPanel =
    connectionState.status === 'failed'
      ? connectionState.kind === 'auth'
        ? 'failed-auth'
        : 'failed-unreachable'
      : connectionState.status === 'connected'
        ? 'connected'
        : 'connecting'

  const connectionBanner =
    connectionState.status === 'reconnecting' ? (
      <div className="reconnect-banner">
        <Banner>Lost connection to the backend — reconnecting…</Banner>
      </div>
    ) : connectionState.status === 'failed' && mode === 'show' ? (
      <div className="reconnect-banner">
        <Banner>
          {connectionState.kind === 'auth'
            ? 'The app and its backend no longer match. Close every Show Media Intake window and open the app again.'
            : "Can't reach the Show Media Intake backend. Close this window and open the app from its desktop shortcut."}
        </Banner>
      </div>
    ) : reconnectedNote ? (
      <div className="reconnect-banner">
        <Banner icon="✓">Reconnected.</Banner>
      </div>
    ) : null

  if (mode === 'show' && loadedShow) {
    return (
      <>
        {connectionBanner}
        <ShowLayout
          show={loadedShow}
          activeView={activeView}
          navDisabled={intakeBusy}
          onNavigate={handleNavigate}
          onSwitchShow={handleSwitchShow}
        >
          {activeView === 'dashboard' && (
            <DashboardView
              show={loadedShow}
              snapshot={dashboard}
              loading={dashboardLoading}
              error={dashboardError}
              dashboardViewPref={dashboardViewPref}
              onRefresh={() => void refreshDashboard(loadedShow.path)}
              onNavigate={setActiveView}
              onDashboardViewChange={setDashboardViewPref}
            />
          )}
          {activeView === 'intake' && (
            <IntakeView
              show={loadedShow}
              onBusyChange={setIntakeBusy}
              onComplete={() => void refreshDashboard(loadedShow.path)}
            />
          )}
          {activeView === 'spec' && <SpecView key={loadedShow.path} show={loadedShow} />}
          {activeView === 'config' && (
            <ConfigView
              show={loadedShow}
              onDirtyChange={setConfigDirty}
              onSaved={(summary) => {
                setLoadedShow(summary)
                setConfigDirty(false)
                void refreshDashboard(summary.path)
              }}
            />
          )}
        </ShowLayout>
      </>
    )
  }

  return (
    <>
      {connectionBanner}
      <LaunchScreen
        recentShows={recentShows}
        loading={launchLoading || actionLoading}
        error={launchError}
        connection={connectionPanel}
        onRetry={retryConnection}
        onSelectShow={(path) => void tryLoadShow(path)}
        onBrowse={() => void handleBrowse()}
        onNewShow={() => setShowNewShowModal(true)}
      />
      {migrationPath && (
        <MigrationModal
          showPath={migrationPath}
          loading={actionLoading}
          onMigrate={() => void handleMigrate()}
          onCancel={() => setMigrationPath(null)}
        />
      )}
      {showNewShowModal && (
        <NewShowModal
          defaultParentPath={DEFAULT_PARENT}
          loading={actionLoading}
          onCreate={(parentPath, showName, showDate, folderName) =>
            void handleCreateShow(parentPath, showName, showDate, folderName)
          }
          onClose={() => setShowNewShowModal(false)}
        />
      )}
    </>
  )
}

export default App
