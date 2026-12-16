/** Verifiable raffle draws against the drand beacon (algorithm ``glassbowl-draw/v1``): the
 * TypeScript port of the Python reference, for checking draws in the browser. Both pass every file
 * in ``vectors/``. */

export { ALGORITHM } from './algorithm.ts'
// The hashing the engine itself uses, for callers that check hashes of their own (the audit
// chain), so an app doesn't bundle a second copy.
export { sha256 } from '@noble/hashes/sha2.js'
export { bytesToHex, concatBytes, hexToBytes } from '@noble/hashes/utils.js'
export { CanonicalJSONError, type CanonicalValue, canonicalJson, MAX_SAFE_INTEGER } from './canonical.ts'
export {
  type Beacon,
  BeaconSignatureInvalidError,
  beaconUrl,
  CHAIN_HASH,
  GENESIS_TIME,
  PERIOD_SECONDS,
  parseBeacon,
  PUBLIC_KEY,
  RELAYS,
  roundAt,
  roundTime,
  signatureIsValid,
  verifyBeacon,
} from './drand.ts'
export { NonIntegerNumber, parseJson } from './json.ts'
export {
  EmptyPoolError,
  entryLeaf,
  entryLeafFromHash,
  leafHash,
  merkleRoot,
  merkleRootFromHashes,
  nodeHash,
  privateColumnsHash,
} from './merkle.ts'
export {
  type Batch,
  type BatchStatus,
  type Commit,
  type Commitment,
  commitmentHash,
  type Disqualify,
  type Entry,
  type ErrorCode,
  type Event,
  parseEvent,
  type PriorWinners,
  type Redraw,
  type Replacement,
  Replay,
  ReplayError,
  replay,
  replayJson,
  type Reveal,
  validateEvent,
  type Void,
} from './raffle.ts'
export { drawOrder, firstPositions, RandomStream, type U64Source, u64be, uniform } from './sampling.ts'
export { deriveSeed, HASH_SIZE } from './seed.ts'
