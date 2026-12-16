/** Parsing JSON as the Python reference does: a number written with a fraction or an exponent
 * (``1.0``, ``1e2``) is not an integer, even when its value is whole. ``JSON.parse`` alone can't
 * tell ``1.0`` from ``1``, so an event log parsed with it would accept ``"round": 1.0``, which the
 * spec (§9, "JSON integers") and the reference reject. */

const INTEGER_TEXT = /^-?(0|[1-9]\d*)$/

/** A JSON number that isn't written as an integer. Nothing accepts it: an event field holding one
 * is ``INVALID_EVENT``, and canonical JSON refuses it. */
export class NonIntegerNumber {
  /** The number as written. */
  readonly source: string

  constructor(source: string) {
    this.source = source
  }
}

type ReviverContext = { source?: string }

/** ``JSON.parse``, with every number not written as an integer replaced by a
 * {@link NonIntegerNumber}. Needs ``JSON.parse`` source text access (Node 22+, Chrome 114+,
 * Firefox 135+, Safari 18.4+); throws where it's missing rather than guess. */
export function parseJson(text: string): unknown {
  return JSON.parse(text, function (_key: string, value: unknown, context?: ReviverContext) {
    if (typeof value !== 'number') return value
    if (context?.source === undefined) {
      throw new Error('this JavaScript engine can’t read how JSON numbers are written: use a current browser')
    }
    return INTEGER_TEXT.test(context.source) ? value : new NonIntegerNumber(context.source)
  } as (key: string, value: unknown) => unknown)
}
