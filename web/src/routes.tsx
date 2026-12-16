import type { RouteObject } from 'react-router'

import { AppLayout } from './layouts/AppLayout'
import { RequireAccount } from './layouts/RequireAccount'
import { Root } from './layouts/Root'
import { Events } from './pages/Events'
import { NotFound } from './pages/NotFound'
import { SignIn } from './pages/SignIn'

export const routes: RouteObject[] = [
  // Internal: needs no account or server, so it sits outside the wake gate; rarely opened, so
  // loaded on demand, out of the main bundle.
  {
    path: '/design',
    lazy: async () => ({ Component: (await import('./pages/DesignPreview')).DesignPreview }),
  },
  {
    element: <Root />,
    children: [
      { path: '/sign-in', element: <SignIn /> },
      {
        element: <RequireAccount />,
        children: [{ element: <AppLayout />, children: [{ path: '/', element: <Events /> }] }],
      },
      { path: '*', element: <NotFound /> },
    ],
  },
]
