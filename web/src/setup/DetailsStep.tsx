import { useState } from 'react'
import { useNavigate } from 'react-router'

import { createEvent, type EventFields, type EventSummary, updateEvent } from '../api'
import { Callout } from '../components/ui/controls'
import { SelectField, TextField } from '../components/ui/TextField'

import { useSetup } from './context'
import { fieldError, messageOf } from './messages'
import { setupPath } from './steps'
import { StepPage } from './StepPage'
import { browserZone, zoneOptions } from './timeZones'

/** Screen 3.1 for a new event: creating it is the first step. */
export function NewEvent() {
  return <DetailsForm />
}

/** Screen 3.1 again, from the stepper: change the event's details. */
export function DetailsStep() {
  const { event, setEvent } = useSetup()
  return <DetailsForm event={event} onSaved={setEvent} />
}

function DetailsForm({ event, onSaved }: { event?: EventSummary; onSaved?: (event: EventSummary) => void }) {
  const navigate = useNavigate()
  const [name, setName] = useState(event?.name ?? '')
  const [date, setDate] = useState(event?.date ?? '')
  const [zone, setZone] = useState(event?.time_zone ?? browserZone())
  const [organiser, setOrganiser] = useState(event?.organiser ?? '')
  const [nameMissing, setNameMissing] = useState(false)
  const [failure, setFailure] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  const save = async () => {
    if (!name.trim()) {
      setNameMissing(true)
      return
    }
    const fields: EventFields = {
      name: name.trim(),
      date: date || null,
      time_zone: zone || null,
      organiser: organiser.trim() || null,
    }
    setBusy(true)
    setFailure(null)
    try {
      const saved = event ? await saveChanges(event, fields) : await createEvent(fields)
      onSaved?.(saved)
      // Replacing the blank form in history, so Back can't create the event twice.
      navigate(setupPath(saved.id, 'entries'), { replace: !event })
    } catch (error) {
      setFailure(error)
      setBusy(false)
    }
  }

  const fieldFailures = ['name', 'date', 'time_zone', 'organiser'].map((field) => fieldError(failure, field))
  const [nameError, dateError, zoneError, organiserError] = fieldFailures

  return (
    <StepPage
      step="details"
      eventId={event?.id}
      title="Name your event"
      intro="This is what the audience sees on the projector and on the audit page."
      error={failure && !fieldFailures.some(Boolean) ? messageOf(failure) : null}
      busy={busy}
      back="/"
      backLabel="Cancel"
      onContinue={() => void save()}
    >
      <div className="setup__fields">
        <TextField
          label="Event name"
          value={name}
          maxLength={200}
          required
          autoComplete="off"
          error={nameMissing && !name.trim() ? 'Give the event a name.' : nameError}
          onChange={(change) => setName(change.target.value)}
        />
        <div className="setup__row">
          <TextField
            label="Date"
            type="date"
            value={date}
            error={dateError}
            onChange={(change) => setDate(change.target.value)}
          />
          <SelectField
            label="Time zone"
            value={zone}
            options={zoneOptions(zone)}
            error={zoneError}
            onChange={(change) => setZone(change.target.value)}
          />
        </div>
        <TextField
          label="Organiser shown publicly"
          value={organiser}
          maxLength={200}
          helper="Shown on the audit page so people know who ran the draw."
          error={organiserError}
          onChange={(change) => setOrganiser(change.target.value)}
        />
        <Callout>
          Free up to 1,000 entries. If your list is bigger, you can buy an Event Pass when you add it.
        </Callout>
      </div>
    </StepPage>
  )
}

/** Sends only the fields that differ, so an unchanged event logs nothing. */
async function saveChanges(event: EventSummary, fields: EventFields): Promise<EventSummary> {
  const changes = Object.fromEntries(
    (Object.keys(fields) as (keyof EventFields)[])
      .filter((key) => fields[key] !== event[key])
      .map((key) => [key, fields[key]]),
  )
  return Object.keys(changes).length ? updateEvent(event.id, changes) : event
}
