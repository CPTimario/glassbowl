/** Canonical JSON for everything that is hashed: RFC 8785 (JCS) with a restricted value domain.
 *
 * Allowed values are strings, booleans, integers with ``|x| ≤ 2^53 - 1``, arrays of allowed values
 * and plain objects. Non-integers and ``null`` are rejected so every implementation produces the
 * same bytes without depending on number formatting; so are ``undefined``, which JSON drops
 * silently, and strings with an unpaired surrogate, which have no UTF-8 encoding. */

import { utf8ToBytes } from '@noble/hashes/utils.js'
import canonicalize from 'canonicalize'

export const MAX_SAFE_INTEGER = 2 ** 53 - 1

export type CanonicalValue = string | boolean | number | readonly CanonicalValue[] | { readonly [key: string]: CanonicalValue }

/** A value outside the canonical JSON domain. */
export class CanonicalJSONError extends Error {}

/** ``value`` as RFC 8785 canonical JSON, UTF-8, after checking its domain. */
export function canonicalJson(value: unknown): Uint8Array {
  check(value, '$')
  return utf8ToBytes(canonicalize(value) as string)
}

function check(value: unknown, path: string): void {
  switch (typeof value) {
    case 'boolean':
      return
    case 'string':
      checkString(value, path)
      return
    case 'number':
      if (!Number.isInteger(value)) throw new CanonicalJSONError(`${path}: ${value} is not an integer`)
      if (Math.abs(value) > MAX_SAFE_INTEGER) throw new CanonicalJSONError(`${path}: integer ${value} is outside ±(2^53 - 1)`)
      return
    case 'object':
      if (value === null) throw new CanonicalJSONError(`${path}: null is not allowed`)
      // canonicalize would serialise what toJSON returns, unchecked.
      if (typeof (value as { toJSON?: unknown }).toJSON === 'function') {
        throw new CanonicalJSONError(`${path}: values with a toJSON method are not allowed`)
      }
      if (Array.isArray(value)) {
        for (let i = 0; i < value.length; i++) check(value[i], `${path}[${i}]`)
        return
      }
      if (!isPlainObject(value)) throw new CanonicalJSONError(`${path}: only plain objects are allowed`)
      for (const [key, item] of Object.entries(value)) {
        checkString(key, `${path} key`)
        check(item, `${path}.${key}`)
      }
      return
    default:
      throw new CanonicalJSONError(`${path}: ${typeof value} is not allowed`)
  }
}

/** Objects from JSON or literals; not Maps, Dates or anything with a ``toJSON`` of its own. */
function isPlainObject(value: object): boolean {
  const proto = Object.getPrototypeOf(value)
  return proto === Object.prototype || proto === null
}

function checkString(value: string, path: string): void {
  if (!value.isWellFormed()) throw new CanonicalJSONError(`${path}: string contains an unpaired surrogate`)
}
