import type { DashboardData, StackConfig, DiagnosisResponse, StackStatus } from '../types'

const BASE = '/api'

async function get<T>(path: string): Promise<T> {
  const r = await fetch(BASE + path)
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`)
  return r.json()
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(BASE + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`)
  return r.json()
}

export const api = {
  stacks: {
    statuses: ()                        => get<StackStatus[]>('/stacks/statuses'),
    dashboard: (id: string)             => get<DashboardData>(`/stacks/${id}/dashboard`),
    config:    (id: string)             => get<StackConfig>(`/stacks/${id}/config`),
    saveConfig:(id: string, d: Record<string, string>) => post<{ok:boolean; message:string}>(`/stacks/${id}/config`, d),
    testConn:  (id: string)             => post<{ok:boolean; message:string}>(`/stacks/${id}/test`, {}),
    ask:       (id: string, question: string, history: {role:string;content:string}[]) =>
                 post<{answer:string; ai_used:boolean}>(`/stacks/${id}/ask`, { question, history }),
  },
  issues: {
    diagnose: (id: string)              => get<DiagnosisResponse>(`/issues/${id}/diagnose`),
    approve:  (id: string, fix: string) => post<{ok:boolean}>(`/issues/${id}/approve`, { fix }),
    ask:      (id: string, question: string, history: {role:string;content:string}[]) =>
                post<{answer:string; ai_used:boolean}>(`/issues/${id}/ask`, { question, history }),
  },
  agent: {
    run: (stack: string)                => post<{ok:boolean}>(`/agent/run`, { stack }),
  },
  global: {
    config:     ()                                          => get<Record<string,string>>('/global/config'),
    saveConfig: (d: Record<string, string>)                 => post<{ok:boolean; message:string}>('/global/config', d),
  },
}

export function createWebSocket(onEvent: (e: MessageEvent) => void): WebSocket {
  const ws = new WebSocket(`ws://${location.host}/ws/events`)
  ws.onmessage = onEvent
  ws.onerror = () => console.warn('WS error — will retry')
  return ws
}
