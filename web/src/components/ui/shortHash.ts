/** ``9f3a71c0…c21e``: enough of a hash to compare by eye; short values are left whole. */
export function shortHash(hex: string, head = 8, tail = 4): string {
  return hex.length <= head + tail + 1 ? hex : `${hex.slice(0, head)}…${hex.slice(-tail)}`
}
