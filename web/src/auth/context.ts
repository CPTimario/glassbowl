import { createContext, useContext } from 'react'

import type { Account } from '../api'

export type Auth = {
  /** ``undefined`` while the first check is running, ``null`` when signed out. */
  account: Account | null | undefined
  setAccount: (account: Account | null) => void
  signOut: () => Promise<void>
}

export const AuthContext = createContext<Auth | null>(null)

export function useAuth(): Auth {
  const auth = useContext(AuthContext)
  if (auth === null) throw new Error('useAuth needs an AuthProvider')
  return auth
}
