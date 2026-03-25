import React, { useState, useEffect } from 'react'
import { useQuery } from 'react-query'
import { useStore } from '../../store'
import { api } from '../../api'
import type { ConnStatus } from '../../types'

const STACK_FIELDS: Record<string, { key: string; label: string; type?: string; placeholder?: string; default?: string }[]> = {
  sonic: [
    { key: 'host',       label: 'Switch hostname / IP',  placeholder: 'switch-01.dc1.local' },
    { key: 'ssh_user',   label: 'SSH username',           default: 'admin' },
    { key: 'ssh_key',    label: 'SSH key path',           default: '~/.ssh/id_rsa' },
    { key: 'gnmi_port',  label: 'gNMI port',             default: '8080' },
    { key: 'redis_port', label: 'Redis port',             default: '6379' },
    { key: 'loss_warn',  label: 'Packet loss warn %',    default: '5' },
    { key: 'loss_crit',  label: 'Packet loss critical %', default: '10' },
    { key: 'temp_crit',  label: 'ASIC temp critical °C', default: '80' },
  ],
  cisco: [
    { key: 'host',     label: 'Device IP',      placeholder: '192.168.1.1' },
    { key: 'username', label: 'Username',        default: 'admin' },
    { key: 'password', label: 'Password',        type: 'password' },
    { key: 'nc_port',  label: 'NETCONF port',   default: '830' },
    { key: 'protocol', label: 'Protocol',        default: 'netconf' },
  ],
  linux: [
    { key: 'hosts',    label: 'Hosts (comma-separated)', placeholder: 'host1,host2' },
    { key: 'ssh_user', label: 'SSH user',                default: 'ubuntu' },
    { key: 'ssh_key',  label: 'SSH key path',            default: '~/.ssh/id_rsa' },
    { key: 'cpu_warn', label: 'CPU warn %',              default: '80' },
    { key: 'mem_warn', label: 'Memory warn %',           default: '85' },
  ],
  k8s: [
    { key: 'kubeconfig',   label: 'Kubeconfig path', default: '~/.kube/config' },
    { key: 'context',      label: 'Context',          default: 'docker-desktop' },
    { key: 'namespace',    label: 'Namespace filter', default: '' },
    { key: 'restart_warn', label: 'Restart warn at',  default: '3' },
    { key: 'restart_crit', label: 'Restart critical', default: '8' },
    { key: 'poll_sec',     label: 'Poll interval (s)', default: '20' },
  ],
  docker: [
    { key: 'socket',      label: 'Docker socket path', default: '/var/run/docker.sock' },
    { key: 'remote_host', label: 'Remote TCP (optional)', placeholder: 'tcp://host:2376' },
    { key: 'mem_warn',    label: 'Memory warn %',     default: '80' },
  ],
}

function ConnIndicator({ status, message }: { status: ConnStatus; message?: string }) {
  const color = status === 'connected' ? 'var(--ok)' : status === 'testing' ? 'var(--warn)' : status === 'error' ? 'var(--crit)' : 'var(--text-dim)'
  const bg    = status === 'connected' ? 'var(--ok-bg)' : status === 'error' ? 'var(--crit-bg)' : 'var(--bg-card)'
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 10,
      padding: '10px 14px',
      background: bg,
      border: `1px solid ${color}`,
      borderRadius: 'var(--radius-sm)',
      marginTop: 8,
    }}>
      <span className={`dot dot-${status === 'connected' ? 'ok' : status === 'error' ? 'crit' : 'warn'}`} />
      <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color }}>
        {message || status}
      </span>
    </div>
  )
}

export function ConfigPanel() {
  const activeStack = useStore(s => s.activeStack)
  const fields = STACK_FIELDS[activeStack] || []

  const { data } = useQuery(['config', activeStack], () => api.stacks.config(activeStack))
  const [values, setValues] = useState<Record<string, string>>({})
  const [connStatus, setConnStatus] = useState<ConnStatus>('disconnected')
  const [connMsg, setConnMsg]       = useState<string>('')
  const [saving, setSaving]         = useState(false)
  const [testing, setTesting]       = useState(false)

  useEffect(() => {
    if (data) {
      setValues(data.fields || {})
      setConnStatus(data.status || 'disconnected')
      setConnMsg(data.message || '')
    } else {
      // seed defaults
      const d: Record<string, string> = {}
      fields.forEach(f => { if (f.default) d[f.key] = f.default })
      setValues(d)
    }
  }, [data, activeStack])

  async function save() {
    setSaving(true)
    try {
      const res = await api.stacks.saveConfig(activeStack, values)
      setConnMsg(res.message || 'Saved')
    } catch { setConnMsg('Save failed') }
    setSaving(false)
  }

  async function testConn() {
    setTesting(true)
    setConnStatus('testing')
    setConnMsg('Testing connection…')
    try {
      const res = await api.stacks.testConn(activeStack)
      setConnStatus(res.ok ? 'connected' : 'error')
      setConnMsg(res.message)
    } catch {
      setConnStatus('error')
      setConnMsg('Connection failed')
    }
    setTesting(false)
  }

  return (
    <div style={{ padding: 20, maxWidth: 560 }}>

      <div style={{ marginBottom: 24 }}>
        <div className="section-label">Connection settings</div>
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {fields.map(f => (
            <div key={f.key} style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <label style={{
                width: 160, flexShrink: 0,
                fontSize: 11, color: 'var(--text-muted)',
                fontFamily: 'var(--font-mono)',
              }}>
                {f.label}
              </label>
              <input
                type={f.type || 'text'}
                placeholder={f.placeholder || f.default || ''}
                value={values[f.key] || ''}
                onChange={e => setValues(v => ({ ...v, [f.key]: e.target.value }))}
                style={{ flex: 1 }}
              />
            </div>
          ))}

          <ConnIndicator status={connStatus} message={connMsg} />
        </div>
      </div>

      {/* Anthropic API key */}
      <div style={{ marginBottom: 24 }}>
        <div className="section-label">AI settings</div>
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <label style={{ width: 160, flexShrink: 0, fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
              Anthropic API key
            </label>
            <input
              type="password"
              placeholder="sk-ant-… (or set ANTHROPIC_API_KEY env var)"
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

      {/* Actions */}
      <div style={{ display: 'flex', gap: 10 }}>
        <button className="btn btn-accent" onClick={save} disabled={saving}>
          {saving ? 'Saving…' : '✓ Save configuration'}
        </button>
        <button className="btn" onClick={testConn} disabled={testing}>
          {testing ? 'Testing…' : '↗ Test connection'}
        </button>
      </div>
    </div>
  )
}
