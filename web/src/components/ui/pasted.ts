export const PASTE_MAX_LINES = 10

/** The lines of a paste box that count: non-blank ones. */
export function pastedLines(value: string): string[] {
  return value.split(/\r?\n/).filter((line) => line.trim() !== '')
}
