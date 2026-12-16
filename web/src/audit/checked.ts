import type { Row } from './record'
import type { BatchCheck } from './verify'

/** Whether a row on the page still says what was checked: a batch revealed, redrawn or voided
 * since isn't "Checked" any more. Kept apart from ``verify`` so the page doesn't load the engine
 * to draw its badges. */
export function stillChecked(row: Row, check: BatchCheck | undefined): boolean {
  return (
    check?.state === 'checked' &&
    check.commitmentHash === row.commitmentHash &&
    check.status === row.status &&
    check.redraws === row.replacements.length &&
    check.winners.join() === row.winners.join()
  )
}

/** Whether the page has moved on since the check: a batch it didn't see, or one that has changed. */
export function changedSince(rows: readonly Row[], checks: readonly BatchCheck[]): boolean {
  return (
    rows.length !== checks.length ||
    rows.some((row) => {
      const check = checks[row.index]
      return check?.state === 'checked' && !stillChecked(row, check)
    })
  )
}
