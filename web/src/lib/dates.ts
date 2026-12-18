/** An event's own calendar day (``2027-04-12``), formatted in UTC so no time zone shifts it. */
function format(day: string, options: Intl.DateTimeFormatOptions): string {
  const [year, month, date] = day.split('-').map(Number)
  return new Intl.DateTimeFormat('en-GB', { ...options, timeZone: 'UTC' })
    .format(new Date(Date.UTC(year, month - 1, date)))
    .replace(',', '')
}

/** "Monday 12 April 2027": the public record's heading. */
export function formatDay(day: string): string {
  return format(day, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
}

/** "Mon 12 Apr 2027": the app's lists and summaries. */
export function formatShortDay(day: string): string {
  return format(day, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
}
