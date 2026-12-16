import { RELAYS } from 'glassbowl-draw'
import { expect, test } from 'vitest'

import headers from '../../public/_headers?raw'

test('the site’s CSP lets the check reach every drand relay', () => {
  const connect = /connect-src ([^;]+);/.exec(headers)?.[1]?.split(' ') ?? []
  for (const relay of RELAYS) expect(connect).toContain(`https://${relay}`)
})
