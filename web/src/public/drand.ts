/** drand quicknet's schedule, as in ``glassbowl_draw.drand``: round 1 at genesis, then one every
 * three seconds. A batch is revealed just after its beacon round comes out. */
const GENESIS_TIME = 1692803367
const PERIOD_SECONDS = 3

/** When ``round`` comes out, in milliseconds since the epoch. */
export const roundTime = (round: number) => (GENESIS_TIME + (round - 1) * PERIOD_SECONDS) * 1000

/** quicknet's chain, as ``glassbowl_draw.drand.CHAIN_HASH``. */
const CHAIN_HASH = '52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971'

/** Where anyone can fetch ``round``'s randomness and signature from drand itself. */
export const beaconUrl = (round: number) => `https://api.drand.sh/${CHAIN_HASH}/public/${round}`

/** A drand round number with thousands separators, as the design shows it: "12,483,281". */
export const formatRound = (beaconRound: number) => beaconRound.toLocaleString('en-US')
