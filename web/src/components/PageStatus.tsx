import type { ReactNode } from 'react'

/** A page whose data didn't load: the alert is all there is. */
export function PageLoadFailed({ children }: { children: ReactNode }) {
  return (
    <main className="page">
      <p role="alert" className="alert">
        {children}
      </p>
    </main>
  )
}

/** A page waiting for its data. */
export function PageLoading({ children }: { children: ReactNode }) {
  return (
    <main className="page" aria-busy="true">
      <p className="muted">{children}</p>
    </main>
  )
}
