/** Initials for the avatar: the first letters of the first two parts of the email's local part
 * (``jo.smith@…`` → ``JS``), or its first letter. */
export function initials(email: string): string {
  const parts = (email.split('@')[0] ?? '').split(/[._+-]+/).filter(Boolean)
  return parts
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase()
}
