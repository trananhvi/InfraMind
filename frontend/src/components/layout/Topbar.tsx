import React from 'react'
import { useStore } from '../../store'
import { api } from '../../api'

const STACK_LABELS: Record<string, string> = {
  sonic: 'SONiC', cisco: 'Cisco', linux: 'Linux', k8s: 'Kubernetes', docker: 'Docker'
}

export function Topbar({ issueCount }: { issueCount: number }) {
  const { activeStack, activeView, stackStatuses } = useStore()
  const status = stackStatuses.find(s => s.id === activeStack)

  async function runAgent() {
    try { await api.agent.run(activeStack) } catch {}
  }

  return (
    <header style={{
      height: 'var(--topbar-h)',
      background: 'var(--bg-panel)',
      borderBottom: '1px solid var(--border)',
      display: 'flex',
      alignItems: 'center',
      padding: '0 20px',
      gap: 12,
      flexShrink: 0,
    }}>
      {/* Breadcrumb */}
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ fontFamily: 'var(--font-head)', fontSize: 15, fontWeight: 600 }}>
          {STACK_LABELS[activeStack]}
        </span>
        <span style={{ color: 'var(--text-dim)' }}>›</span>
        <span style={{
          fontFamily: 'var(--font-mono)',
          fontSize: 11,
          color: 'var(--text-muted)',
          textTransform: 'uppercase',
          letterSpacing: '.08em',
        }}>
          {activeView}
        </span>

        {/* Connection status */}
        {status && (
          <span style={{ marginLeft: 8 }}
            className={`badge ${
              status.conn_status === 'connected'  ? 'badge-ok'   :
              status.conn_status === 'testing'    ? 'badge-info' :
              status.conn_status === 'error'      ? 'badge-crit' : ''
            }`}
          >
            {status.conn_status}
          </span>
        )}

        {/* Issue count badge */}
        {issueCount > 0 && activeView === 'dashboard' && (
          <span className="badge badge-crit">{issueCount} issue{issueCount !== 1 ? 's' : ''}</span>
        )}
      </div>

      {/* Actions */}
      <div style={{ display: 'flex', gap: 8 }}>
        <button className="btn" onClick={() => window.location.reload()}>
          ↺ Refresh
        </button>
        <button className="btn btn-accent" onClick={runAgent}>
          ▶ Run agent
        </button>
      </div>
    </header>
  )
}
