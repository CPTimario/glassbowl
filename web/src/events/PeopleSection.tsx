import { type FormEvent, useCallback, useState } from 'react'

import { ApiError, type EventSummary, inviteOperator, listMembers, type Member, removeOperator } from '../api'
import { Button } from '../components/ui/Button'
import { Dialog } from '../components/ui/Dialog'
import { TextField } from '../components/ui/TextField'
import { fieldError, messageOf } from '../lib/errorMessages'
import { useLoaded } from '../lib/useLoaded'

const ROLE_LABEL = { owner: 'Owner', operator: 'Operator' } as const

/** Who's on the event. The owner adds operators (on a plan that has them) and removes them;
 * operators see the list only. */
export function PeopleSection({ event }: { event: EventSummary }) {
  const load = useCallback(() => listMembers(event.id), [event.id])
  const { value: loaded, failed, error } = useLoaded(load)
  const [members, setMembers] = useState<Member[] | null>(null)
  const [removing, setRemoving] = useState<Member | null>(null)
  const shown = members ?? loaded
  const owner = event.role === 'owner'

  return (
    <section className="event-page__section" aria-labelledby="people-heading">
      <h2 id="people-heading" className="heading-3">
        People
      </h2>
      {failed && <p role="alert" className="alert">The people on this event didn’t load. {messageOf(error)}</p>}
      {!failed && !shown && <p className="muted">Loading…</p>}
      {shown && (
        <ul className="people" aria-label="People on this event">
          {shown.map((member) => (
            <li key={member.account_id} className="people__row">
              <span className="people__email">{member.email}</span>
              <span className="small muted">{ROLE_LABEL[member.role]}</span>
              {owner && member.role === 'operator' && (
                <Button
                  variant="ghost"
                  size="small"
                  aria-label={`Remove ${member.email}`}
                  onClick={() => setRemoving(member)}
                >
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {owner && shown && (
        <InviteForm eventId={event.id} allowed={event.limits.operators} onAdded={(m) => setMembers([...shown, m])} />
      )}
      {removing && shown && (
        <RemoveDialog
          eventId={event.id}
          member={removing}
          onClose={() => setRemoving(null)}
          onRemoved={() => {
            setMembers(shown.filter((m) => m.account_id !== removing.account_id))
            setRemoving(null)
          }}
        />
      )}
    </section>
  )
}

function InviteForm({
  eventId,
  allowed,
  onAdded,
}: {
  eventId: string
  allowed: boolean
  onAdded: (member: Member) => void
}) {
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<{ field?: string; other?: string }>({})

  if (!allowed) return <p className="muted">Operators who help run the draw come with the Event Pass.</p>

  async function onSubmit(submit: FormEvent) {
    submit.preventDefault()
    if (!email.trim()) return setFailure({ field: 'Enter their email address.' })
    setBusy(true)
    setFailure({})
    try {
      onAdded(await inviteOperator(eventId, email.trim()))
      setEmail('')
    } catch (error) {
      const field = fieldError(error, 'email')
      setFailure(field ? { field } : { other: messageOf(error) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="people__invite" noValidate onSubmit={onSubmit}>
      <TextField
        label="Add an operator"
        type="email"
        autoComplete="off"
        value={email}
        placeholder="name@example.org"
        helper="We email them a link to sign in. Operators run the draw; only you can change or void it."
        error={failure.field}
        onChange={(change) => setEmail(change.target.value)}
      />
      {failure.other && (
        <p role="alert" className="alert">
          {failure.other}
        </p>
      )}
      <div>
        <Button type="submit" variant="secondary" aria-busy={busy || undefined} disabled={busy}>
          Add operator
        </Button>
      </div>
    </form>
  )
}

function RemoveDialog({
  eventId,
  member,
  onClose,
  onRemoved,
}: {
  eventId: string
  member: Member
  onClose: () => void
  onRemoved: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  async function remove() {
    setBusy(true)
    setFailure(null)
    try {
      await removeOperator(eventId, member.account_id)
      onRemoved()
    } catch (error) {
      // Removed already, from another tab: the list catches up.
      if (error instanceof ApiError && error.status === 404) return onRemoved()
      setFailure(messageOf(error))
      setBusy(false)
    }
  }

  return (
    <Dialog title={`Remove ${member.email}?`} tone="danger" onClose={onClose}>
      <div className="dialog__form">
        <p>
          They lose access to this event at once, and the public record shows that an operator was removed. They
          don’t get an email.
        </p>
        {failure && (
          <p role="alert" className="alert">
            {failure}
          </p>
        )}
        <div className="dialog__actions">
          <Button variant="danger" aria-busy={busy || undefined} disabled={busy} onClick={remove}>
            Remove operator
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
