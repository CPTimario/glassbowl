import { VerifiedIcon } from '../icons'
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

/** The strip along the bottom: what was proved, and where anyone can check it. */
export function ProofStrip({ checkUrl }: { checkUrl: string }) {
  const shown = checkUrl.replace(/^https?:\/\//, '')
  return (
    <footer className="proof-strip">
      <span className="proof-strip__claim">
        <VerifiedIcon />
        Locked in before the random number existed
      </span>
      <a className="proof-strip__link" href={checkUrl}>
        Check it yourself: {shown}
      </a>
    </footer>
  )
}
