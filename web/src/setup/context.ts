import { createContext, useContext } from 'react'

import type { EventSummary, Inspection } from '../api'

/** A file chosen on the entries step, kept while its columns are picked: it's only sent to the
 * server for good once the columns are chosen. */
export type Upload = { file: File; inspection: Inspection }

export type Setup = {
  event: EventSummary
  setEvent: (event: EventSummary) => void
  upload: Upload | null
  setUpload: (upload: Upload | null) => void
  /** Whether the last import numbered the entries itself; ``null`` when not known here. */
  autoIds: boolean | null
  setAutoIds: (auto: boolean | null) => void
}

export const SetupContext = createContext<Setup | null>(null)

export function useSetup(): Setup {
  const setup = useContext(SetupContext)
  if (!setup) throw new Error('useSetup is for the steps inside SetupLayout')
  return setup
}
