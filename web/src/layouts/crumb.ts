import { createContext, useContext, useEffect } from 'react'

/** Sets the page's name after the lockup in the top bar ("glassbowl / Spring Fair"). */
export const CrumbContext = createContext<(name: string | null) => void>(() => {})

/** Where a page can put buttons on the right of the top bar, with ``createPortal``. */
export const TopbarActionsContext = createContext<HTMLElement | null>(null)

/** Shows ``name`` in the top bar while the calling page is open. */
export function useCrumb(name: string | null | undefined) {
  const setCrumb = useContext(CrumbContext)
  useEffect(() => {
    setCrumb(name ?? null)
    return () => setCrumb(null)
  }, [name, setCrumb])
}
