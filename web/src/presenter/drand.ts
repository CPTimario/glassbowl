/** drand quicknet's schedule, as in ``glassbowl_draw.drand``: round 1 at genesis, then one every
 * three seconds. A batch is revealed just after its beacon round comes out. */
const GENESIS_TIME = 1692803367
const PERIOD_SECONDS = 3

/** When ``round`` comes out, in milliseconds since the epoch. */
export const roundTime = (round: number) => (GENESIS_TIME + (round - 1) * PERIOD_SECONDS) * 1000
