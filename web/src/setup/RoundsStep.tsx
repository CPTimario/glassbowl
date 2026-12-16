import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'

import { addRound, type RevealMode, type Round, type RoundFields, listRounds, updateRound } from '../api'
import { PlusIcon } from '../components/icons'
import { Button } from '../components/ui/Button'
import { Toggle } from '../components/ui/controls'
import { SegmentedControl } from '../components/ui/SegmentedControl'
import { TextField } from '../components/ui/TextField'

import { useSetup } from './context'
import { fieldError, messageOf } from './messages'
import { roundSummary } from './rounds'
import { setupPath } from './steps'
import { StepPage } from './StepPage'

/** Which round is open for editing: its number, or ``'new'`` for one being added. */
type Editing = number | 'new' | null

/** Screen 3.5: one card per round (prize category); one open for editing at a time. */
export function RoundsStep() {
  const { event } = useSetup()
  const navigate = useNavigate()
  const [rounds, setRounds] = useState<Round[] | null>(null)
  const [editing, setEditing] = useState<Editing>(null)
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    listRounds(event.id)
      .then((found) => {
        if (!current) return
        setRounds(found)
        if (found.length === 0) setEditing('new')
      })
      .catch((error: unknown) => current && setFailure(messageOf(error)))
    return () => {
      current = false
    }
  }, [event.id])

  const saved = (round: Round) => {
    setRounds((all) => {
      const others = (all ?? []).filter((each) => each.number !== round.number)
      return [...others, round].sort((a, b) => a.number - b.number)
    })
    setEditing(null)
    setFailure(null)
  }

  const proceed = () => {
    if (editing !== null) setFailure('Save or cancel the round you’re editing first.')
    else if (!rounds?.length) setFailure('Add at least one round.')
    else navigate(setupPath(event.id, 'lock'))
  }

  const nextNumber = (rounds?.at(-1)?.number ?? 0) + 1
  return (
    <StepPage
      step="rounds"
      eventId={event.id}
      title="Set up the rounds"
      intro="A round is one prize category. Its winners are drawn in batches, each locked in before its random number exists."
      error={failure}
      continueDisabled={rounds === null}
      back={setupPath(event.id, 'check')}
      onContinue={proceed}
    >
      <div className="rounds">
        {rounds?.map((round) =>
          editing === round.number ? (
            <RoundEditor
              key={round.number}
              eventId={event.id}
              number={round.number}
              initial={round}
              onSaved={saved}
              onCancel={() => setEditing(null)}
            />
          ) : (
            <div key={round.number} className="round-card">
              <div className="round-card__text">
                <h2 className="round-card__title">
                  Round {round.number} · {round.prize}
                </h2>
                <p className="small muted">{roundSummary(round)}</p>
              </div>
              <Button
                variant="ghost"
                size="small"
                disabled={editing !== null}
                aria-label={`Edit round ${round.number}`}
                onClick={() => setEditing(round.number)}
              >
                Edit
              </Button>
            </div>
          ),
        )}
        {editing === 'new' && (
          <RoundEditor
            eventId={event.id}
            number={nextNumber}
            canCancel={Boolean(rounds?.length)}
            onSaved={saved}
            onCancel={() => setEditing(null)}
          />
        )}
        {rounds !== null && editing === null && (
          <div>
            <Button variant="secondary" onClick={() => setEditing('new')}>
              <PlusIcon />
              Add a round
            </Button>
          </div>
        )}
      </div>
    </StepPage>
  )
}

const REVEAL_OPTIONS = [
  { value: 'batch', label: 'Whole batch' },
  { value: 'one', label: 'One at a time' },
] as const

/** Numbers stay text while typed, so a cleared box doesn't become 0. */
type Draft = Omit<RoundFields, 'winners' | 'batch_size' | 'alternates'> & {
  winners: string
  batch_size: string
  alternates: string
}

const draftOf = (round?: Round): Draft => ({
  prize: round?.prize ?? '',
  winners: String(round?.winners ?? 10),
  batch_size: String(round?.batch_size ?? 5),
  alternates: round ? String(round.alternates) : '',
  prior_winners: round?.prior_winners ?? 'EXCLUDE',
  live_view: round?.live_view ?? true,
  reveal_mode: round?.reveal_mode ?? 'batch',
})

function RoundEditor({
  eventId,
  number,
  initial,
  canCancel = true,
  onSaved,
  onCancel,
}: {
  eventId: string
  number: number
  initial?: Round
  canCancel?: boolean
  onSaved: (round: Round) => void
  onCancel: () => void
}) {
  const [draft, setDraft] = useState(() => draftOf(initial))
  const [failure, setFailure] = useState<unknown>(null)
  const [prizeMissing, setPrizeMissing] = useState(false)
  const [busy, setBusy] = useState(false)
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft((was) => ({ ...was, [key]: value }))

  const save = async () => {
    if (!draft.prize.trim()) {
      setPrizeMissing(true)
      return
    }
    const fields: RoundFields = {
      ...draft,
      prize: draft.prize.trim(),
      winners: Number(draft.winners),
      batch_size: Number(draft.batch_size),
      alternates: draft.alternates.trim() === '' ? null : Number(draft.alternates),
    }
    setBusy(true)
    setFailure(null)
    try {
      onSaved(initial ? await updateRound(eventId, number, fields) : await addRound(eventId, fields))
    } catch (error) {
      setFailure(error)
      setBusy(false)
    }
  }

  const errors = {
    prize: prizeMissing && !draft.prize.trim() ? 'Name the prize.' : fieldError(failure, 'prize'),
    winners: fieldError(failure, 'winners'),
    batch_size: fieldError(failure, 'batch_size'),
    alternates: fieldError(failure, 'alternates'),
  }
  const general = failure && !Object.values(errors).some(Boolean) ? messageOf(failure) : null
  const number_ = (key: 'winners' | 'batch_size' | 'alternates') => ({
    type: 'number',
    inputMode: 'numeric' as const,
    min: key === 'alternates' ? 0 : 1,
    value: draft[key],
    error: errors[key],
    onChange: (change: { target: { value: string } }) => set(key, change.target.value),
  })

  return (
    <fieldset
      className="round-editor"
      disabled={busy}
      onKeyDown={(key) => {
        // Enter in a field saves this round, not the whole step (the form around it).
        if (key.key === 'Enter' && key.target instanceof HTMLInputElement) {
          key.preventDefault()
          void save()
        }
      }}
    >
      <legend className="round-editor__title">Round {number}</legend>
      <div className="round-editor__numbers">
        <TextField
          label="Prize"
          value={draft.prize}
          maxLength={200}
          placeholder="e.g. Raffle prizes"
          error={errors.prize}
          onChange={(change) => set('prize', change.target.value)}
        />
        <TextField label="Winners" {...number_('winners')} />
        <TextField label="Per batch" {...number_('batch_size')} />
        <TextField
          label="Alternates"
          placeholder={draft.batch_size}
          helper="Next in line if a winner isn’t there."
          {...number_('alternates')}
        />
      </div>
      <div className="round-editor__choices">
        <div className="choice">
          <span className="choice__label">Earlier winners</span>
          <Toggle
            checked={draft.prior_winners === 'EXCLUDE'}
            onChange={(change) => set('prior_winners', change.target.checked ? 'EXCLUDE' : 'INCLUDE')}
          >
            Leave out winners of earlier rounds
          </Toggle>
          <p className="field__helper">On by default. Turn off if one person may win twice.</p>
        </div>
        <div className="choice">
          <span className="choice__label">Reveal on the projector</span>
          <SegmentedControl<RevealMode>
            label="Reveal on the projector"
            options={REVEAL_OPTIONS}
            value={draft.reveal_mode}
            onChange={(mode) => set('reveal_mode', mode)}
          />
          <p className="field__helper">The default for this round. You can still change it per batch on the night.</p>
        </div>
        <div className="choice">
          <span className="choice__label">Live view</span>
          <Toggle checked={draft.live_view} onChange={(change) => set('live_view', change.target.checked)}>
            Publish each batch as it’s drawn
          </Toggle>
          <p className="field__helper">Turn off to hold this round’s results until all its winners are drawn.</p>
        </div>
      </div>
      {general && (
        <p role="alert" className="alert">
          {general}
        </p>
      )}
      <div className="round-editor__actions">
        <Button size="small" aria-busy={busy || undefined} onClick={() => void save()}>
          Save round
        </Button>
        {canCancel && (
          <Button variant="ghost" size="small" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </fieldset>
  )
}
