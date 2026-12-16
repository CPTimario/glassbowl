import type { PublicResult } from '../../public/publicApi'
import type { Bundle } from '../verify'

/** The page's results for a bundle, as the server publishes them: each batch as of the last audit
 * record about its commitment (its commit, then the reveal, redraws and void before the next
 * commit; disqualifications aren't about one batch). */
export function resultsOf(bundle: Bundle): PublicResult[] {
  const last: number[] = []
  for (const record of bundle.audit) {
    if (record.type === 'draw.commit') last.push(record.seq)
    else if (record.type.startsWith('draw.') && record.type !== 'draw.disqualify' && last.length > 0) last[last.length - 1] = record.seq
  }
  return bundle.batches.map((batch, i) => ({ ...batch, seq: last[i]! }))
}
