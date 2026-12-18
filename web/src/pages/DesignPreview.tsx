import { type ReactNode, useState } from 'react'

import { Lockup, Symbol } from '../components/Logo'
import { PoolMotif } from '../components/PoolMotif'
import { ArrowLeftIcon, PlusIcon } from '../components/icons'
import { ProjectorWinner, ProjectorWinnerGrid, ProofStrip } from '../components/presenter/Projector'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { BatchResultCard, CountdownCard, WinnerCard } from '../components/ui/cards'
import { FingerprintChip } from '../components/ui/FingerprintChip'
import { SegmentedControl } from '../components/ui/SegmentedControl'
import { PasteBox, TextField } from '../components/ui/TextField'
import './DesignPreview.css'

const FINGERPRINT = '9f3a71c0d2e84b6a1f0c5d7e9b3a2c4d6e8f0a1b3c5d7e9f1a2b4c6d8e0fc21e'
const WINNERS = [
  { id: 'GB-0042', label: 'Table 4 – Santos family' },
  { id: 'GB-0117', label: 'Volunteer desk' },
  { id: 'GB-0309', label: 'Door prize box' },
]
const GRID = [
  ['GB-0007', 'Santos family'],
  ['GB-0211', 'Booth 3'],
  ['GB-0390', 'A. Lim'],
  ['GB-0015', 'M. Reyes'],
  ['GB-0128', 'Table 9'],
  ['GB-0402', 'J. Cruz'],
  ['GB-0266', 'Choir'],
  ['GB-0019', 'K. Tan'],
  ['GB-0333', 'Volunteer desk'],
  ['GB-0087', 'R. Bautista'],
].map(([id, label]) => ({ id, label }))

const REVEAL_MODES = [
  { value: 'batch', label: 'Whole batch' },
  { value: 'one', label: 'One at a time' },
] as const

/** ``/design``: every base component in both themes, for checking against the Penpot board.
 * Internal: nothing links here, and it needs no account or server. */
export function DesignPreview() {
  return (
    <main className="preview">
      <header className="preview__intro">
        <Lockup />
        <h1 className="heading-1">Design system</h1>
        <p className="muted">
          Tokens and base components from the Penpot “1 · Components” board. The left column
          is always light; the right is always dark.
        </p>
      </header>
      <div className="preview__themes">
        <section className="preview__theme theme-light" aria-label="Light theme">
          <Components theme="light" />
        </section>
        <section className="preview__theme theme-dark" aria-label="Dark theme">
          <Components theme="dark" />
        </section>
      </div>
      <section className="preview__projector theme-dark" aria-label="Presenter, large display">
        <h2 className="label muted">Presenter · large display (at 40%)</h2>
        <div className="projector preview__screen">
          <ProjectorWinner winner={WINNERS[0]} />
          <PoolMotif className="preview__pool" />
        </div>
        <div className="projector preview__screen">
          <ProjectorWinnerGrid winners={GRID} />
        </div>
        <div className="projector">
          <ProofStrip checkUrl="https://glassbowl.app/v/spring-fair-2027" />
        </div>
      </section>
    </main>
  )
}

function Components({ theme }: { theme: string }) {
  const [mode, setMode] = useState<'batch' | 'one'>('batch')
  const [pasted, setPasted] = useState('Table 4 – Santos family\nTable 7 – Reyes\nVolunteer desk\nDoor prize box')
  return (
    <>
      <Group title="Colour">
        <div className="preview__swatches">
          {['bg', 'surface', 'border', 'text', 'muted', 'primary', 'primary-tint', 'accent', 'verified', 'void', 'pending', 'info'].map(
            (name) => (
              <span key={name} className="preview__swatch">
                <span className={`preview__chip preview__chip--${name}`} />
                <span className="caption">{name}</span>
              </span>
            ),
          )}
        </div>
      </Group>
      <Group title="Type">
        <p className="display">Display 40</p>
        <p className="heading-1">Heading 1 · 32</p>
        <p className="heading-2">Heading 2 · 24</p>
        <p className="heading-3">Heading 3 · 20</p>
        <p>Body 16: the raffle draw that proves itself.</p>
        <p className="small muted">Small 14, muted</p>
        <p className="label">Label 12</p>
        <p className="mono">mono 9f3a71c0…c21e · round 12483201 · GB-0042</p>
      </Group>
      <Group title="Buttons">
        <div className="preview__row">
          <Button>Draw batch 3</Button>
          <Button variant="secondary">Download ID list</Button>
          <Button variant="ghost">Cancel</Button>
          <Button variant="danger">Void batch</Button>
          <Button disabled>Draw batch 3</Button>
        </div>
        <div className="preview__row">
          <Button size="small">Open console</Button>
          <Button variant="secondary">
            <ArrowLeftIcon />
            Back
          </Button>
          <Button>
            <PlusIcon />
            New event
          </Button>
          <SegmentedControl label="Reveal mode" name={`mode-${theme}`} options={REVEAL_MODES} value={mode} onChange={setMode} />
        </div>
      </Group>
      <Group title="Inputs">
        <div className="preview__grid">
          <TextField label="Event name" defaultValue="Spring Fair Raffle 2027" />
          <TextField label="Public ID column" placeholder="Ticket number" />
          <TextField label="Public ID column" defaultValue="Ticket number" error="Duplicate IDs in rows 14 and 52." />
        </div>
        <PasteBox
          label="Paste entries · one per line, up to 10"
          helper="IDs E-1 to E-4 are assigned automatically. More than 10? Upload a CSV, Excel or TXT file."
          value={pasted}
          onChange={(event) => setPasted(event.target.value)}
        />
      </Group>
      <Group title="Badges and chips">
        <div className="preview__row">
          <Badge kind="verified" />
          <Badge kind="void" />
          <Badge kind="pending" />
          <Badge kind="redraw">Redraw · no-show</Badge>
          <Badge kind="live" />
          <Badge kind="free" />
          <Badge kind="pass" />
          <FingerprintChip value={FINGERPRINT} />
        </div>
        <div className="preview__row">
          <Badge kind="locked" size="small" />
          <Badge kind="neutral" size="small">
            Setting up
          </Badge>
          <Badge kind="verified" size="small">
            Finished · all checked
          </Badge>
        </div>
      </Group>
      <Group title="Cards">
        <div className="preview__cards">
          <BatchResultCard title="Round 2 · Batch 3" winners={WINNERS} fingerprint={FINGERPRINT} randomNumber="12,483,201" />
          <CountdownCard secondsLeft={7} detail="Locked in at 14:02:11. The random number arrives in 7 seconds. Nobody knows the result yet, not even us." />
          <WinnerCard eyebrow="Winner · Round 2" winner={WINNERS[0]} />
        </div>
      </Group>
      <Group title="Logo">
        <div className="preview__row">
          <Symbol size={64} />
          <Symbol size={32} />
          <Lockup />
        </div>
      </Group>
    </>
  )
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="preview__group">
      <h2 className="label muted">{title}</h2>
      {children}
    </div>
  )
}
