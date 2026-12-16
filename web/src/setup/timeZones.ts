type Option = { value: string; label: string }

export const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone

function offset(zone: string): string {
  const name = new Intl.DateTimeFormat('en-US', { timeZone: zone, timeZoneName: 'shortOffset' })
    .formatToParts(new Date())
    .find((part) => part.type === 'timeZoneName')?.value
  return (name ?? 'GMT').replace('GMT', 'UTC')
}

let cached: Option[] | null = null

/** Every IANA zone the browser knows, as "Asia/Manila (UTC+8)", plus ``current`` if it isn't
 * one of them (an alias such as ``UTC``). */
export function zoneOptions(current: string): Option[] {
  cached ??= Intl.supportedValuesOf('timeZone').map((zone) => ({
    value: zone,
    label: `${zone.replaceAll('_', ' ')} (${offset(zone)})`,
  }))
  if (!current || cached.some((option) => option.value === current)) return cached
  return [{ value: current, label: `${current} (${offset(current)})` }, ...cached]
}
