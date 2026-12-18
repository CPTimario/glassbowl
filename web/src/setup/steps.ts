import { eventPath } from '../paths'

export const STEPS = [
  { path: 'details', name: 'Event' },
  { path: 'rounds', name: 'Rounds' },
  { path: 'entries', name: 'Entries' },
  { path: 'columns', name: 'Columns' },
  { path: 'check', name: 'Check IDs' },
  { path: 'lock', name: 'Lock in' },
] as const

export type StepPath = (typeof STEPS)[number]['path']

export const setupPath = (eventId: string, step: StepPath) =>
  `${eventPath(eventId)}/setup/${step}`
