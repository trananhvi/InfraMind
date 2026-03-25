import React, { useEffect } from 'react'
import { QueryClient, QueryClientProvider } from 'react-query'
import { useStore } from './store'
import { api } from './api'
import { useLiveEvents } from './hooks/useLiveEvents'
import { Sidebar }       from './components/layout/Sidebar'
import { Topbar }        from './components/layout/Topbar'
import { DashboardPanel } from './components/dashboard/DashboardPanel'
import { ConfigPanel }    from './components/config/ConfigPanel'
import { GlobalSettings } from './components/config/GlobalSettings'
import { IssueDrawer }   from './components/dashboard/IssueDrawer'

const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 10_000 } } })

function Inner() {
  const { activeView, drawerIssue, stackStatuses, setStatuses } = useStore()
  useLiveEvents()

  useEffect(() => {
    async function poll() {
      try { setStatuses(await api.stacks.statuses()) } catch {}
    }
    poll()
    const id = setInterval(poll, 20_000)
    return () => clearInterval(id)
  }, [setStatuses])

  const activeStatus = stackStatuses.find(s => s.id === useStore.getState().activeStack)
  const issueCount   = (activeStatus?.issue_count || 0) + (activeStatus?.warn_count || 0)

  return (
    <div style={{ display: 'flex', height: '100vh', overflow: 'hidden' }}>
      <Sidebar />
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <Topbar issueCount={issueCount} />
        <main style={{ flex: 1, overflowY: 'auto' }}>
          {activeView === 'global-settings'
            ? <GlobalSettings />
            : activeView === 'dashboard'
              ? <DashboardPanel />
              : <ConfigPanel />}
        </main>
      </div>
      {drawerIssue && <IssueDrawer />}
    </div>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={qc}>
      <Inner />
    </QueryClientProvider>
  )
}
