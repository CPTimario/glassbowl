import { useState } from 'react'

import { type Batch, type RoundState, redrawWinner, voidBatch } from '../api'
import { RedrawIcon, VoidIcon } from '../components/icons'
import { Button } from '../components/ui/Button'
import { Callout } from '../components/ui/controls'
import { Dialog } from '../components/ui/Dialog'
import { SelectField, TextField } from '../components/ui/TextField'
import { fieldError, messageOf } from '../lib/errorMessages'

import { ordinal } from './progress'

type Props = {
  eventId: string
  batch: Batch
  onDone: (state: RoundState) => void
  onClose: () => void
}

/** Screen 4.4: replace one winner of the latest batch with the next in the locked-in order. */
export function RedrawDialog({ eventId, batch, onDone, onClose }: Props) {
  const [entryId, setEntryId] = useState(batch.winners[0]?.id ?? '')
  const [reason, setReason] = useState('')
  const [missing, setMissing] = useState(false)
  const [failure, setFailure] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    if (!reason.trim()) {
      setMissing(true)
      return
    }
    setBusy(true)
    setFailure(null)
    try {
      onDone(await redrawWinner(eventId, batch.round, batch.batch, entryId, reason.trim()))
    } catch (error) {
      setFailure(error)
      setBusy(false)
    }
  }

  const reasonError = missing && !reason.trim() ? 'Say why, for the public record.' : fieldError(failure, 'reason')
  return (
    <Dialog title="Redraw a winner" icon={<RedrawIcon size={24} />} onClose={onClose}>
      <form
        className="dialog__form"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          if (!busy) void submit()
        }}
      >
        <SelectField
          label="Winner who can’t take the prize"
          value={entryId}
          options={batch.winners.map((winner) => ({
            value: winner.id,
            label: winner.label && winner.label !== winner.id ? `${winner.id} · ${winner.label}` : winner.id,
          }))}
          onChange={(change) => setEntryId(change.target.value)}
        />
        <TextField
          label="Reason (required)"
          value={reason}
          maxLength={200}
          placeholder="e.g. Not here when called"
          helper="Shown on the public record next to the redraw."
          error={reasonError}
          onChange={(change) => setReason(change.target.value)}
        />
        <Callout>
          The next in the locked-in order wins. Nobody picks the replacement, and {entryId} can’t win again this
          round.
        </Callout>
        {failure && !reasonError ? (
          <p role="alert" className="alert">
            {messageOf(failure)}
          </p>
        ) : null}
        <div className="dialog__actions">
          <Button type="submit" aria-busy={busy || undefined} disabled={busy}>
            <RedrawIcon />
            Redraw {entryId}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

/** Screen 4.5: void the latest batch (owner only). It stays in the record, marked void. */
export function VoidDialog({ eventId, batch, voids, onDone, onClose }: Props & { voids: number }) {
  const [reason, setReason] = useState('')
  const [missing, setMissing] = useState(false)
  const [failure, setFailure] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    if (!reason.trim()) {
      setMissing(true)
      return
    }
    setBusy(true)
    setFailure(null)
    try {
      onDone(await voidBatch(eventId, batch.round, batch.batch, reason.trim()))
    } catch (error) {
      setFailure(error)
      setBusy(false)
    }
  }

  const reasonError = missing && !reason.trim() ? 'Say why, for the public record.' : fieldError(failure, 'reason')
  return (
    <Dialog title={`Void batch ${batch.batch}?`} icon={<VoidIcon size={24} />} tone="danger" onClose={onClose}>
      <form
        className="dialog__form"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          if (!busy) void submit()
        }}
      >
        <p>
          Only the event owner can void. Use it when a batch can’t stand, for example the wrong round was drawn.
        </p>
        <TextField
          label="Reason (required)"
          value={reason}
          maxLength={200}
          placeholder="e.g. Drawn for the wrong prize table"
          helper="Shown on the public record."
          error={reasonError}
          onChange={(change) => setReason(change.target.value)}
        />
        <div className="callout callout--stack">
          <p>
            Batch {batch.batch} and its winners stay in the record, marked void. To draw again, a new batch is locked
            in to a new random number.
          </p>
          <p className="callout__strong">
            Voids are counted publicly. This would be the {ordinal(voids + 1)} in this event.
          </p>
        </div>
        {failure && !reasonError ? (
          <p role="alert" className="alert">
            {messageOf(failure)}
          </p>
        ) : null}
        <div className="dialog__actions">
          <Button type="submit" variant="danger" aria-busy={busy || undefined} disabled={busy}>
            <VoidIcon size={20} />
            Void batch {batch.batch}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
