import React, { useState } from 'react'
import { useQuery } from 'react-query'
import { LineChart, Line, ResponsiveContainer, Tooltip, XAxis } from 'recharts'
import { useStore } from '../../store'
import { api } from '../../api'
import type { Issue } from '../../types'

function MetricCard({ label, value, sub, alert }: {
  label: string; value: string | number; sub?: string; alert?: boolean
}) {
  return (
    <div className="card" style={{
      borderColor: alert ? 'var(--crit)' : 'var(--border)',
      background: alert ? 'rgba(239,68,68,.04)' : 'var(--bg-card)',
    }}>
      <div style={{ fontSize: 10, fontFamily: 'var(--font-mono)', color: 'var(--text-dim)', letterSpacing: '.08em', textTransform: 'uppercase', marginBottom: 6 }}>
        {label}
      </div>
      <div style={{
        fontSize: 26,
        fontFamily: 'var(--font-mono)',
        fontWeight: 500,
        color: alert ? 'var(--crit)' : 'var(--text)',
        lineHeight: 1.1,
      }}>
        {value}
      </div>
      {sub && <div style={{ fontSize: 10, color: 'var(--text-dim)', marginTop: 4, fontFamily: 'var(--font-mono)' }}>{sub}</div>}
    </div>
  )
}

function IssueRow({ issue }: { issue: Issue }) {
  const openDrawer = useStore(s => s.openDrawer)
  const sev = issue.severity
  const color = sev === 'critical' ? 'var(--crit)' : sev === 'warn' ? 'var(--warn)' : 'var(--info)'

  return (
    <div
      onClick={() => openDrawer(issue)}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 10,
        padding: '10px 14px',
        background: 'var(--bg-card)',
        border: '1px solid var(--border)',
        borderLeft: `3px solid ${color}`,
        borderRadius: 'var(--radius-sm)',
        cursor: 'pointer',
        transition: 'background .12s, border-color .12s',
      }}
      onMouseEnter={e => (e.currentTarget.style.background = 'var(--bg-hover)')}
      onMouseLeave={e => (e.currentTarget.style.background = 'var(--bg-card)')}
    >
      <span className={`badge badge-${sev === 'warn' ? 'warn' : sev === 'critical' ? 'crit' : 'info'}`} style={{ flexShrink: 0 }}>
        {sev.toUpperCase()}
      </span>
      <span style={{
        flex: 1, fontFamily: 'var(--font-mono)', fontSize: 12,
        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
      }}>
        {issue.entity}
      </span>
      <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--text-muted)', flexShrink: 0 }}>
        {issue.metric}={typeof issue.value === 'number' ? issue.value.toFixed(1) : issue.value}
      </span>
      <span style={{ fontSize: 10, color: 'var(--text-dim)', fontFamily: 'var(--font-mono)', flexShrink: 0 }}>
        {new Date(issue.timestamp).toLocaleTimeString()}
      </span>
      <span style={{ color: 'var(--text-dim)', fontSize: 14, flexShrink: 0 }}>›</span>
    </div>
  )
}

export function DashboardPanel() {
  const activeStack = useStore(s => s.activeStack)
  const [chatHistory, setChatHistory] = useState<{role:string;content:string}[]>([])
  const [chatInput, setChatInput]     = useState('')
  const [chatLoading, setChatLoading] = useState(false)
  const [prevStack, setPrevStack]     = useState(activeStack)
  if (activeStack !== prevStack) { setChatHistory([]); setChatInput(''); setPrevStack(activeStack) }

  async function sendChat() {
    const q = chatInput.trim()
    if (!q) return
    setChatInput('')
    const newHistory = [...chatHistory, { role: 'user', content: q }]
    setChatHistory(newHistory)
    setChatLoading(true)
    try {
      const res = await api.stacks.ask(activeStack, q, chatHistory)
      setChatHistory(h => [...h, { role: 'assistant', content: res.answer }])
    } catch {
      setChatHistory(h => [...h, { role: 'assistant', content: 'Failed to get response.' }])
    }
    setChatLoading(false)
  }

  const { data, isLoading, error } = useQuery(
    ['dashboard', activeStack],
    () => api.stacks.dashboard(activeStack),
    { refetchInterval: 15_000 }
  )

  if (isLoading) return (
    <div style={{ padding: 32, fontFamily: 'var(--font-mono)', fontSize: 12, color: 'var(--text-dim)' }}>
      Loading {activeStack} data…
    </div>
  )

  if (error) return (
    <div style={{ padding: 32, fontFamily: 'var(--font-mono)', fontSize: 12, color: 'var(--crit)' }}>
      Agent not connected. Configure the stack first, or start the backend.
    </div>
  )

  if (!data) return null

  const metrics = Object.entries(data.metrics)
  const issues  = data.issues   || []
  const healthy = data.healthy  || []
  const history = data.history  || []

  return (
    <div style={{ padding: 20, display: 'flex', flexDirection: 'column', gap: 24 }}>

      {/* Metric cards */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
        gap: 10,
      }}>
        {metrics.slice(0, 8).map(([k, v]) => {
          const strV = String(v)
          const alert = strV.includes('CRIT') || (typeof v === 'number' && k.toLowerCase().includes('loss') && v > 5)
          return <MetricCard key={k} label={k} value={strV} alert={alert} />
        })}
      </div>

      {/* Sparkline */}
      {history.length > 0 && (
        <div className="card" style={{ padding: '12px 16px' }}>
          <div className="section-label" style={{ marginBottom: 8 }}>metric history (30 min)</div>
          <ResponsiveContainer width="100%" height={80}>
            <LineChart data={history} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
              <XAxis dataKey="t" hide />
              <Tooltip
                contentStyle={{ background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 4, fontSize: 10, fontFamily: 'var(--font-mono)' }}
                labelStyle={{ color: 'var(--text-dim)' }}
              />
              <Line type="monotone" dataKey="v" stroke="var(--accent)" strokeWidth={1.5} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Issues */}
      <div>
        <div className="section-label">
          Issues ({issues.length})
        </div>
        {issues.length === 0 ? (
          <div style={{
            padding: '20px 16px',
            fontFamily: 'var(--font-mono)',
            fontSize: 11,
            color: 'var(--ok)',
            background: 'var(--ok-bg)',
            border: '1px solid var(--ok)',
            borderRadius: 'var(--radius-sm)',
          }}>
            ✓ No active issues
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {issues.map(i => <IssueRow key={i.id} issue={i} />)}
          </div>
        )}
      </div>

      {/* Healthy items */}
      {healthy.length > 0 && (
        <div>
          <div className="section-label">Healthy ({healthy.length})</div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            {healthy.slice(0, 8).map((h, i) => (
              <div key={i} style={{
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                padding: '7px 14px',
                background: 'var(--bg-card)',
                border: '1px solid var(--border)',
                borderRadius: 'var(--radius-sm)',
              }}>
                <span className="dot dot-ok" />
                <span style={{ flex: 1, fontFamily: 'var(--font-mono)', fontSize: 12 }}>{h.name}</span>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--text-muted)' }}>{h.value}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Stack Q&A */}
      <div>
        <div className="section-label" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          Ask AI about this stack
          <span className="badge badge-ai">Claude</span>
        </div>
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: 14 }}>
          {chatHistory.map((m, i) => (
            <div key={i} style={{
              padding: '8px 12px',
              borderRadius: 'var(--radius-sm)',
              fontSize: 12,
              lineHeight: 1.6,
              fontFamily: m.role === 'user' ? 'var(--font-mono)' : 'inherit',
              background: m.role === 'user' ? 'var(--bg-hover)' : 'rgba(0,212,255,.04)',
              border: `1px solid ${m.role === 'user' ? 'var(--border)' : 'var(--accent-dim)'}`,
              color: 'var(--text)',
              whiteSpace: 'pre-wrap',
            }}>
              {m.content}
            </div>
          ))}
          {chatLoading && (
            <div style={{ fontSize: 11, color: 'var(--text-dim)', fontFamily: 'var(--font-mono)' }}>
              Thinking...
            </div>
          )}
          <div style={{ display: 'flex', gap: 8 }}>
            <input
              type="text"
              placeholder={`Ask about ${activeStack.toUpperCase()}...`}
              value={chatInput}
              onChange={e => setChatInput(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && sendChat()}
              disabled={chatLoading}
              style={{ flex: 1 }}
            />
            <button className="btn btn-accent" onClick={sendChat}
              disabled={chatLoading || !chatInput.trim()}
              style={{ padding: '6px 14px', flexShrink: 0 }}>
              Ask
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
