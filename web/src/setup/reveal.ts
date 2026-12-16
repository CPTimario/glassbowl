import type { RevealMode } from '../api'

export const REVEAL_OPTIONS: readonly { value: RevealMode; label: string }[] = [
  { value: 'batch', label: 'Whole batch' },
  { value: 'one', label: 'One at a time' },
]
