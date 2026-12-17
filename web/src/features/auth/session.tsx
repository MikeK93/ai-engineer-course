import { createContext, useContext, type ReactNode } from 'react'

const SessionGateContext = createContext(false)

export function SessionGateProvider({
  ready,
  children,
}: {
  ready: boolean
  children: ReactNode
}) {
  return (
    <SessionGateContext.Provider value={ready}>
      {children}
    </SessionGateContext.Provider>
  )
}

export function useSessionReady(): boolean {
  return useContext(SessionGateContext)
}
