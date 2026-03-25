import { useEffect, useRef } from 'react'
import { useStore } from '../store'
import { createWebSocket } from '../api'
import type { InfraEvent } from '../types'

export function useLiveEvents() {
  const pushEvent = useStore(s => s.pushEvent)
  const wsRef = useRef<WebSocket | null>(null)

  useEffect(() => {
    function connect() {
      const ws = createWebSocket((msg) => {
        try {
          const evt: InfraEvent = JSON.parse(msg.data)
          pushEvent(evt)
        } catch { /* ignore malformed */ }
      })
      ws.onclose = () => {
        // auto-reconnect after 3s
        setTimeout(connect, 3000)
      }
      wsRef.current = ws
    }
    connect()
    return () => { wsRef.current?.close() }
  }, [pushEvent])
}
