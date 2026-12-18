import type { Member } from '../api'

/** "3 people · 1 owner, 2 operators", or "1 person" while only the owner is on it. */
export function countLine(members: Member[]): string {
  const people = members.length === 1 ? '1 person' : `${members.length} people`
  const operators = members.filter((m) => m.role === 'operator').length
  if (operators === 0) return people
  const owners = members.length - operators
  return `${people} · ${owners} ${owners === 1 ? 'owner' : 'owners'}, ${operators} ${operators === 1 ? 'operator' : 'operators'}`
}

/** Two letters for the avatar: the first of each of the first two parts of the address's name. */
export function initials(email: string): string {
  const parts = email.split('@')[0].split(/[._\-+]+/).filter(Boolean)
  const letters = parts.length > 1 ? parts[0][0] + parts[1][0] : (parts[0] ?? email).slice(0, 2)
  return letters.toUpperCase()
}
