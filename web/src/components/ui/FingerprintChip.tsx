import { shortHash } from './shortHash'

/** A commitment hash (or pool root) as a chip: the first 8 and last 4 hex digits, enough to
 * compare by eye or ear (64 digits read aloud help no one); the whole value is in the tooltip. */
export function FingerprintChip({ value, label = 'fingerprint' }: { value: string; label?: string }) {
  return (
    <span className="chip" title={value}>
      <span className="chip__key">{label}</span>
      <code className="chip__value">{shortHash(value)}</code>
    </span>
  )
}
