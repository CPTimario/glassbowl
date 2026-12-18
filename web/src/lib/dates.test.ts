import { expect, test } from 'vitest'

import { formatDay, formatDayEnding, formatShortDay, formatUntil } from './dates'

test('an event’s calendar day is formatted without a time zone shifting it', () => {
  expect(formatDay('2027-04-12')).toBe('Monday 12 April 2027')
  expect(formatShortDay('2027-04-12')).toBe('Mon 12 Apr 2027')
})

test('a day ending at a midnight in the event’s zone is the day before that midnight', () => {
  expect(formatDayEnding('2027-04-12T16:00:00Z', 'Asia/Manila')).toBe('Mon 12 Apr')
  expect(formatDayEnding('2027-04-03T23:00:00Z', 'Europe/London')).toBe('Sat 3 Apr')
  expect(formatDayEnding('2027-04-03T00:00:00Z', null)).toBe('Fri 2 Apr UTC')
})

test('an end is the end of a day when it’s a midnight in this event’s zone, and the moment when it isn’t', () => {
  expect(formatUntil('2027-04-03T16:00:00Z', 'Asia/Manila')).toBe('the end of Sat 3 Apr')
  // A London event's end, as a Manila event sees it: 7 in the morning there.
  expect(formatUntil('2027-04-02T23:00:00Z', 'Asia/Manila')).toBe('7:00 AM on Sat 3 Apr')
  expect(formatUntil('2027-04-02T23:00:00Z', 'Europe/London')).toBe('the end of Fri 2 Apr')
  // Across the clock change in New York (forward on 14 March 2027).
  expect(formatUntil('2027-03-15T04:00:00Z', 'America/New_York')).toBe('the end of Sun 14 Mar')
  expect(formatUntil('2027-03-15T05:00:00Z', 'America/New_York')).toBe('1:00 AM on Mon 15 Mar')
  // Without a zone, in UTC, saying so.
  expect(formatUntil('2027-04-03T00:00:00Z', null)).toBe('the end of Fri 2 Apr UTC')
  expect(formatUntil('2027-04-02T23:00:00Z', null)).toBe('11:00 PM UTC on Fri 2 Apr')
})
