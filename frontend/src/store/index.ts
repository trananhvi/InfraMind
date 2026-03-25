import { create } from 'zustand'
import type { StackId, ViewId, Issue, InfraEvent, StackStatus } from '../types'

interface AppState {
  activeStack:  StackId
  activeView:   ViewId
  drawerIssue:  Issue | null
  liveEvents:   InfraEvent[]
  stackStatuses: StackStatus[]

  setStack:    (s: StackId) => void
  setView:     (v: ViewId)  => void
  openDrawer:  (i: Issue)   => void
  closeDrawer: ()           => void
  pushEvent:   (e: InfraEvent) => void
  setStatuses: (s: StackStatus[]) => void
}

export const useStore = create<AppState>((set) => ({
  activeStack:   'k8s',
  activeView:    'dashboard',
  drawerIssue:   null,
  liveEvents:    [],
  stackStatuses: [],

  setStack:  (activeStack)  => set({ activeStack, activeView: 'dashboard' }),
  setView:   (activeView)   => set({ activeView }),
  openDrawer: (drawerIssue) => set({ drawerIssue }),
  closeDrawer: ()           => set({ drawerIssue: null }),
  pushEvent: (e) => set((s) => ({
    liveEvents: [e, ...s.liveEvents].slice(0, 200)
  })),
  setStatuses: (stackStatuses) => set({ stackStatuses }),
}))
