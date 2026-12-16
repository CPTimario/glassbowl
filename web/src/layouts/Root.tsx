import { Outlet } from 'react-router'

import { AuthProvider } from '../auth/AuthProvider'
import { WakeGate } from '../wake/WakeGate'

export function Root() {
  return (
    <WakeGate>
      <AuthProvider>
        <Outlet />
      </AuthProvider>
    </WakeGate>
  )
}
