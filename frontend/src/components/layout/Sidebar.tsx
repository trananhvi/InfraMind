import React from 'react'
import { useStore } from '../../store'
import type { StackId } from '../../types'

const STACKS: { id: StackId; label: string; icon: string }[] = [
  { id: 'sonic',  label: 'SONiC',      icon: 'N' },
  { id: 'cisco',  label: 'Cisco',      icon: 'C' },
  { id: 'linux',  label: 'Linux',      icon: 'L' },
  { id: 'k8s',    label: 'Kubernetes', icon: 'K' },
  { id: 'docker', label: 'Docker',     icon: 'D' },
]

export function Sidebar() {
  const { activeStack, activeView, stackStatuses, setStack, setView } = useStore()

  function statusDot(id: StackId) {
    const s = stackStatuses.find(x => x.id === id)
    if (!s) return 'dot-dim'
    if (s.conn_status !== 'connected') return 'dot-dim'
    if (s.issue_count > 0)  return 'dot-crit'
    if (s.warn_count  > 0)  return 'dot-warn'
    return 'dot-ok'
  }

  function issueLabel(id: StackId) {
    const s = stackStatuses.find(x => x.id === id)
    if (!s || s.conn_status !== 'connected') return null
    const n = s.issue_count + s.warn_count
    if (n === 0) return null
    return n
  }

  return (
    <aside style={{
      width: 'var(--sidebar-w)',
      background: 'var(--bg-panel)',
      borderRight: '1px solid var(--border)',
      display: 'flex',
      flexDirection: 'column',
      flexShrink: 0,
      height: '100vh',
    }}>
      {/* Logo */}
      <div style={{
        padding: '20px 18px 16px',
        borderBottom: '1px solid var(--border)',
      }}>
        <div style={{
          fontFamily: 'var(--font-head)',
          fontSize: 18,
          fontWeight: 700,
          letterSpacing: '-.01em',
          color: 'var(--accent)',
        }}>
          INFRA<span style={{ color: 'var(--text)' }}>MIND</span>
        </div>
        <div style={{ fontSize: 10, color: 'var(--text-dim)', marginTop: 2, fontFamily: 'var(--font-mono)', letterSpacing: '.08em' }}>
          AI INFRASTRUCTURE MONITOR
        </div>
      </div>

      {/* Stack list */}
      <nav style={{ flex: 1, overflowY: 'auto', padding: '8px 0' }}>
        {STACKS.map(stack => {
          const isActive = activeStack === stack.id
          const dot = statusDot(stack.id)
          const issues = issueLabel(stack.id)
          return (
            <div key={stack.id}>
              {/* Stack header */}
              <button
                onClick={() => setStack(stack.id)}
                style={{
                  width: '100%',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  padding: '9px 18px',
                  background: isActive ? 'var(--bg-hover)' : 'transparent',
                  border: 'none',
                  borderLeft: isActive ? '2px solid var(--accent)' : '2px solid transparent',
                  color: isActive ? 'var(--text)' : 'var(--text-muted)',
                  fontFamily: 'var(--font-head)',
                  fontSize: 13,
                  fontWeight: isActive ? 600 : 400,
                  textAlign: 'left',
                  cursor: 'pointer',
                  transition: 'all .15s',
                }}
              >
                <span className={`dot ${dot}`} />
                <span style={{ flex: 1 }}>{stack.label}</span>
                {issues !== null && (
                  <span style={{
                    fontSize: 10,
                    fontFamily: 'var(--font-mono)',
                    background: 'var(--crit-bg)',
                    color: 'var(--crit)',
                    border: '1px solid var(--crit)',
                    borderRadius: 10,
                    padding: '1px 6px',
                  }}>{issues}</span>
                )}
              </button>

              {/* Sub-menu */}
              {isActive && (
                <div style={{ padding: '2px 0 4px' }}>
                  {(['dashboard', 'config'] as const).map(view => (
                    <button
                      key={view}
                      onClick={() => setView(view)}
                      style={{
                        width: '100%',
                        display: 'flex',
                        alignItems: 'center',
                        gap: 8,
                        padding: '6px 18px 6px 36px',
                        background: activeView === view ? 'rgba(0,212,255,.06)' : 'transparent',
                        border: 'none',
                        color: activeView === view ? 'var(--accent)' : 'var(--text-dim)',
                        fontSize: 12,
                        fontFamily: 'var(--font-mono)',
                        textAlign: 'left',
                        cursor: 'pointer',
                        textTransform: 'uppercase',
                        letterSpacing: '.06em',
                      }}
                    >
                      {view === 'dashboard' ? '▸ Dashboard' : '⚙ Config'}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )
        })}
      </nav>

      {/* Footer */}
      <div style={{
        padding: '12px 18px',
        borderTop: '1px solid var(--border)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
      }}>
        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-dim)', letterSpacing: '.05em' }}>
          v1.0.0 · CLAUDE SONNET
        </span>
        <button
          onClick={() => setView('global-settings')}
          title="Global AI settings"
          style={{
            background: activeView === 'global-settings' ? 'var(--bg-hover)' : 'transparent',
            border: '1px solid var(--border)',
            borderRadius: 'var(--radius-sm)',
            color: activeView === 'global-settings' ? 'var(--accent)' : 'var(--text-dim)',
            cursor: 'pointer',
            fontSize: 14,
            padding: '3px 7px',
            lineHeight: 1,
          }}
        >
          {'⚙'}
        </button>
      </div>
    </aside>
  )
}
