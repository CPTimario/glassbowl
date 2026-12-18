import { expect, test } from 'vitest'

import { looksPersonal } from './ids'

test('a column of phone numbers looks personal, in international, US or Philippine local form', () => {
  for (const phone of ['+63 917 123 4567', '555-123-4567', '(555) 123 4567', '0917-123-4567', '0917 123 4567']) {
    expect(looksPersonal('Ticket', [phone])).toBe(true)
  }
})

test('ticket numbers and plain codes don’t look personal', () => {
  expect(looksPersonal('Ticket', ['09171234567', '1042', 'T-0042', 'A-17'])).toBe(false)
})

test('a personal header or an email address looks personal', () => {
  expect(looksPersonal('Mobile', ['1042'])).toBe(true)
  expect(looksPersonal('Code', ['ana@example.com'])).toBe(true)
})

test('a header only containing "tel" inside a word doesn’t look personal', () => {
  expect(looksPersonal('Hotel', ['1042'])).toBe(false)
  expect(looksPersonal('Tel', ['1042'])).toBe(true)
})
