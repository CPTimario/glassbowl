import { useEffect, useState } from 'react'

export type Loaded<T> = {
  /** The last answer, or ``null`` until one comes. */
  value: T | null
  /** Whether a load failed; ``error`` says why. */
  failed: boolean
  error: unknown
}

/** Runs ``load`` and keeps its answer, and runs it again whenever ``load`` changes, so pass a
 * stable function (a module's own, or ``useCallback``). An answer that arrives after ``load`` has
 * changed or the component has gone is dropped. */
export function useLoaded<T>(load: () => Promise<T>): Loaded<T> {
  const [loaded, setLoaded] = useState<Loaded<T>>({ value: null, failed: false, error: null })

  useEffect(() => {
    let current = true
    load()
      .then((value) => current && setLoaded((was) => ({ ...was, value })))
      .catch((error: unknown) => current && setLoaded((was) => ({ ...was, failed: true, error })))
    return () => {
      current = false
    }
  }, [load])

  return loaded
}
