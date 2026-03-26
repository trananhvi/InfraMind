import React, { useEffect, useState } from 'react'
import { useStore } from '../../store'
import { api } from '../../api'
import type { DiagnosisResponse } from '../../types'

export function IssueDrawer() {
  const { drawerIssue, closeDrawer } = useStore()
  const [diagnosis, setDiagnosis] = useState<DiagnosisResponse | null>(null)
  const [loading, setLoading]     = useState(false)
  const [approving, setApproving] = useState<string | null>(null)
  const [approved, setApproved]   = useState<string | null>(null)
  const [chatHistory, setChatHistory] = useState<{role:string;content:string}[]>([])
  const [chatInput, setChatInput]     = useState('')
  const [chatLoading, setChatLoading] = useState(false)

  useEffect(() => {
    if (!drawerIssue) { setDiagnosis(null); setChatHistory([]); return }
    setLoading(true)
    setApproved(null)
    api.issues.diagnose(drawerIssue.id)
      .then(setDiagnosis)
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [drawerIssue?.id])

  if (!drawerIssue) return null

  async function approve(fix: string) {
    if (!drawerIssue) return
    setApproving(fix)
    try {
      await api.issues.approve(drawerIssue.id, fix)
      setApproved(fix)
    } catch {}
    setApproving(null)
  }

  async function sendChat() {
    const q = chatInput.trim()
    if (!q || !drawerIssue) return
    setChatInput('')
    const newHistory = [...chatHistory, { role: 'user', content: q }]
    setChatHistory(newHistory)
    setChatLoading(true)
    try {
      const res = await api.issues.ask(drawerIssue.id, q, chatHistory)
      setChatHistory(h => [...h, { role: 'assistant', content: res.answer }])
    } catch {
      setChatHistory(h => [...h, { role: 'assistant', content: 'Failed to get response.' }])
    }
    setChatLoading(false)
  }

  const sev = drawerIssue.severity
  const sevColor = sev === 'critical' ? 'var(--crit)' : sev === 'warn' ? 'var(--warn)' : 'var(--info)'

  return (
    <>
      {/* Backdrop */}
      <div onClick={closeDrawer} style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.6)',
        zIndex: 40, backdropFilter: 'blur(2px)',
      }} />

      {/* Drawer */}
      <aside style={{
        position: 'fixed', right: 0, top: 0, bottom: 0,
        width: 440,
        background: 'var(--bg-panel)',
        borderLeft: `1px solid ${sevColor}`,
        zIndex: 50,
        display: 'flex',
        flexDirection: 'column',
        animation: 'slideIn .2s ease-out',
      }}>
        <style>{`@keyframes slideIn{from{transform:translateX(40px);opacity:0}to{transform:translateX(0);opacity:1}}`}</style>

        {/* Header */}
        <div style={{
          padding: '16px 20px',
          borderBottom: '1px solid var(--border)',
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
            <span className={`badge badge-${sev === 'warn' ? 'warn' : sev === 'critical' ? 'crit' : 'info'}`}>
              {sev.toUpperCase()}
            </span>
            <button onClick={closeDrawer} style={{
              background: 'none', border: 'none',
              color: 'var(--text-dim)', fontSize: 20, lineHeight: 1,
              cursor: 'pointer', padding: '0 4px',
            }}>×</button>
          </div>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 12, color: 'var(--text)' }}>
            {drawerIssue.entity}
          </div>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--text-muted)' }}>
            {drawerIssue.metric} = {drawerIssue.value}
          </div>
        </div>

        {/* Body */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: 20 }}>

          {/* Details */}
          <section>
            <div className="section-label">Details</div>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <tbody>
                {[
                  ['Detected', new Date(drawerIssue.timestamp).toLocaleTimeString()],
                  ['Tags', drawerIssue.tags.slice(0,4).join(', ')],
                  ...Object.entries(drawerIssue.raw).slice(0,4).map(([k,v]) => [k, String(v)]),
                ].map(([k,v]) => (
                  <tr key={k} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={{ padding: '6px 0', color: 'var(--text-muted)', width: 100, fontSize: 11 }}>{k}</td>
                    <td style={{ padding: '6px 0', fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--text)' }}>{v}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          {/* AI Diagnosis */}
          <section>
            <div className="section-label" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              AI diagnosis
              <span className="badge badge-ai">Claude</span>
            </div>

            {loading && (
              <div style={{
                background: 'var(--bg-card)',
                border: '1px solid var(--border)',
                borderRadius: 'var(--radius)',
                padding: 14,
                fontFamily: 'var(--font-mono)',
                fontSize: 11,
                color: 'var(--text-dim)',
              }}>
                Analysing with Claude…
                <span style={{ animation: 'blink 1s step-end infinite' }}>_</span>
                <style>{`@keyframes blink{50%{opacity:0}}`}</style>
              </div>
            )}

            {!loading && diagnosis && (
              <div style={{
                background: 'rgba(0,212,255,.04)',
                border: '1px solid var(--accent-dim)',
                borderRadius: 'var(--radius)',
                padding: 14,
                fontSize: 12,
                lineHeight: 1.7,
                color: 'var(--text)',
              }}>
                {diagnosis.diagnosis}
              </div>
            )}

            {!loading && !diagnosis && (
              <div style={{ fontSize: 11, color: 'var(--text-dim)', fontFamily: 'var(--font-mono)' }}>
                No diagnosis available. Set ANTHROPIC_API_KEY to enable AI diagnosis.
              </div>
            )}
          </section>

          {/* Suggested fixes */}
          {diagnosis?.fixes && diagnosis.fixes.length > 0 && (
            <section>
              <div className="section-label">Suggested fixes</div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {diagnosis.fixes.map((fix, i) => {
                  const isDone = approved === fix.label
                  const isWorking = approving === fix.label
                  return (
                    <button
                      key={i}
                      disabled={isWorking || !!approved}
                      onClick={() => fix.requires_approval ? approve(fix.label) : null}
                      className={`btn${i === 0 ? ' btn-accent' : ''}`}
                      style={{
                        width: '100%', justifyContent: 'space-between',
                        padding: '9px 14px',
                        opacity: (isWorking || (!!approved && !isDone)) ? .4 : 1,
                      }}
                    >
                      <span>{isDone ? '✓ ' : ''}{fix.label}</span>
                      {fix.requires_approval && !isDone && (
                        <span style={{ fontSize: 9, color: 'var(--text-dim)', fontFamily: 'var(--font-mono)', textTransform: 'uppercase', letterSpacing: '.06em' }}>
                          {isWorking ? 'executing…' : 'needs approval'}
                        </span>
                      )}
                    </button>
                  )
                })}
                <div style={{ fontSize: 10, color: 'var(--text-dim)', fontFamily: 'var(--font-mono)', textAlign: 'center', marginTop: 4 }}>
                  Write operations require explicit approval
                </div>
              </div>
            </section>
          )}

          {/* Follow-up chat */}
          {chatHistory.length > 0 && (
            <section>
              <div className="section-label">Follow-up</div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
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
                    Thinking…<span style={{ animation: 'blink 1s step-end infinite' }}>_</span>
                  </div>
                )}
              </div>
            </section>
          )}
        </div>

        {/* Chat input pinned to bottom */}
        <div style={{
          padding: '12px 20px',
          borderTop: '1px solid var(--border)',
          display: 'flex',
          gap: 8,
        }}>
          <input
            type="text"
            placeholder="Ask a follow-up question..."
            value={chatInput}
            onChange={e => setChatInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && sendChat()}
            disabled={chatLoading}
            style={{ flex: 1 }}
          />
          <button className="btn btn-accent" onClick={sendChat} disabled={chatLoading || !chatInput.trim()}
            style={{ padding: '6px 14px', flexShrink: 0 }}>
            Ask
          </button>
        </div>
      </aside>
    </>
  )
}
