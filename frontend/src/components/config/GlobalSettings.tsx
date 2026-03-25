import React, { useState, useEffect } from 'react'
import { useQuery } from 'react-query'
import { api } from '../../api'

export function GlobalSettings() {
  const { data } = useQuery('global-config', () => api.global.config())
  const [values, setValues] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const [msg, setMsg]       = useState('')

  useEffect(() => {
    if (data) setValues(data)
  }, [data])

  async function save() {
    setSaving(true)
    try {
      const res = await api.global.saveConfig(values)
      setMsg(res.message || 'Saved')
    } catch {
      setMsg('Save failed')
    }
    setSaving(false)
    setTimeout(() => setMsg(''), 3000)
  }

  return (
    <div style={{ padding: 20, maxWidth: 560 }}>
      <div style={{ marginBottom: 24 }}>
        <div className="section-label">AI settings (all stacks)</div>
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <label style={{ width: 160, flexShrink: 0, fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
              Anthropic API key
            </label>
            <input
              type="password"
              placeholder="sk-ant-... (or set ANTHROPIC_API_KEY env var)"
              value={values['anthropic_key'] || ''}
              onChange={e => setValues(v => ({ ...v, anthropic_key: e.target.value }))}
              style={{ flex: 1 }}
            />
          </div>
          <div style={{ fontSize: 10, color: 'var(--text-dim)', fontFamily: 'var(--font-mono)', padding: '0 4px' }}>
            Used for AI diagnosis, fix suggestions, and cross-stack correlation. Optional — mock mode used if absent.
          </div>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
        <button className="btn btn-accent" onClick={save} disabled={saving}>
          {saving ? 'Saving...' : 'Save'}
        </button>
        {msg && <span style={{ fontSize: 11, color: 'var(--ok)', fontFamily: 'var(--font-mono)' }}>{msg}</span>}
      </div>
    </div>
  )
}
