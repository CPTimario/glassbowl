import { InfoIcon, LockIcon, VerifiedIcon } from '../icons'
import type { Winner } from '../ui/cards'

/** The large-display pieces of the presenter window (#21). They size with the viewport (see
 * ``.projector`` in components.css), and are always dark, as the room is. */

/** One winner, for the one-at-a-time reveal. */
export function ProjectorWinner({ winner }: { winner: Winner }) {
  return (
    <div className="projector-winner">
      <p className="projector-winner__id">{winner.id}</p>
      {winner.label && <p className="projector-winner__label">{winner.label}</p>}
    </div>
  )
}

export const WINNERS_PER_SCREEN = 10

/** One screen of a whole-batch reveal: up to 10 winners, 5 × 2, in committed order. */
export function ProjectorWinnerGrid({ winners }: { winners: readonly Winner[] }) {
  if (winners.length > WINNERS_PER_SCREEN) {
    throw new Error(`a screen shows at most ${WINNERS_PER_SCREEN} winners`)
  }
  return (
    <ol className="projector-grid">
      {winners.map((winner) => (
        <li key={winner.id}>
          <ProjectorWinner winner={winner} />
        </li>
      ))}
    </ol>
  )
}

export type ProofKind = 'verified' | 'locked' | 'void'

/** The strip along the bottom: what was proved, and where anyone can check it. ``locked`` is
 * for a batch still counting down, with its fingerprint; ``void`` for a batch that was voided. */
export function ProofStrip({ checkUrl, kind = 'verified', fingerprint }: {
  checkUrl: string
  kind?: ProofKind
  fingerprint?: string
}) {
  const shown = checkUrl.replace(/^https?:\/\//, '')
  return (
    <footer className="proof-strip">
      <span className={`proof-strip__claim proof-strip__claim--${kind}`}>
        {kind === 'verified' && (
          <>
            <VerifiedIcon />
            Locked in before the random number existed
          </>
        )}
        {kind === 'locked' && (
          <>
            <LockIcon />
            Locked in{fingerprint && ` · fingerprint ${fingerprint}`}
          </>
        )}
        {kind === 'void' && (
          <>
            <InfoIcon />
            The void stays in the public record
          </>
        )}
      </span>
      <a className="proof-strip__link" href={checkUrl} target="_blank" rel="noreferrer">
        <span className="visually-hidden">Check it yourself: </span>
        {shown}
      </a>
    </footer>
  )
}
