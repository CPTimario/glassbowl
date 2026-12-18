/** The ID the server gives entry ``n`` of ``count`` when the list has none: ``GB-0001``…,
 * zero-padded to the list size, at least four digits (``parsing.assign_ids``). */
export function autoId(n: number, count: number): string {
  return `GB-${String(n).padStart(Math.max(4, String(count).length), '0')}`
}

/** "GB-0001 to GB-0086", or the one ID of a one-entry list. */
export const idRange = (first: string, last: string) => (first === last ? first : `${first} to ${last}`)

export const autoIdRange = (count: number) => idRange(autoId(1, count), autoId(count, count))
