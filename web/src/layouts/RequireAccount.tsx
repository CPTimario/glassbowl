import { Navigate, Outlet } from 'react-router'

import { useAuth } from '../auth/context'

export function RequireAccount() {
  const { account } = useAuth()
  if (account === undefined) return null // still checking
  return account ? <Outlet /> : <Navigate to="/sign-in" replace />
}
