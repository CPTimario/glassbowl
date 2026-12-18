import { useCallback, useContext, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { Navigate, useParams } from 'react-router'

import { auditHead, type Batch, drawBatch, type EventSummary, getEvent, getRoundState, listRounds, type RoundState } from '../api'
import { LockIcon, PlusIcon, ProjectorIcon, VerifiedIcon } from '../components/icons'
import { PageLoadFailed, PageLoading } from '../components/PageStatus'
import { Button } from '../components/ui/Button'
import { Dialog } from '../components/ui/Dialog'
import { TopbarActionsContext, useCrumb } from '../layouts/crumb'
import { messageOf } from '../lib/errorMessages'
import { useNow } from '../lib/time'
import { useLoaded } from '../lib/useLoaded'
import { eventPath } from '../paths'
import { openPresenter } from '../presenter/channel'
import { PlanBadge } from '../setup/PlanBadge'
import { RoundEditor } from '../setup/RoundEditor'

import { RedrawDialog, VoidDialog } from './dialogs'
import { currentRound, latestBatch, progressOf } from './progress'
import { RoundPanel } from './RoundPanel'
import { type StreamRecord, useEventStream } from './useEventStream'
import { usePresenterLink } from './usePresenterLink'
import { useRoundStates } from './useRoundStates'
import './console.css'

/** After a batch's random number is due, how long to wait for the stream before asking. */
const LATE_RESULT_MS = 5000

type Loaded = { event: EventSummary; rounds: RoundState[]; head: number }

/** Screens 4.1–4.5: where the operator draws the event's batches, round by round. */
export function ConsolePage() {
  const { eventId = '' } = useParams()
  const load = useCallback(async (): Promise<Loaded> => {
    // The head first: the stream starts after it, so nothing committed while loading is missed.
    const head = await auditHead(eventId)
    const [event, rounds] = await Promise.all([getEvent(eventId), listRounds(eventId)])
    const states = await Promise.all(rounds.map((round) => getRoundState(eventId, round.number)))
    return { event, rounds: states, head: head.seq }
  }, [eventId])
  const { value: loaded, failed, error } = useLoaded(load)
  useCrumb(loaded?.event.name)

  if (failed) return <PageLoadFailed>The console didn’t load. {messageOf(error)}</PageLoadFailed>
  if (!loaded) return <PageLoading>Loading the console…</PageLoading>
  if (loaded.event.frozen_at === null) return <Navigate to={eventPath(eventId)} replace />
  return <Console eventId={eventId} initial={loaded} />
}

function Console({ eventId, initial }: { eventId: string; initial: Loaded }) {
  const { event, head } = initial
  const owner = event.role === 'owner'
  const { rounds, applyRound, reloadRound, reloadAll } = useRoundStates(eventId, initial.rounds)
  // The round on screen: the one being drawn, until the operator moves on ("Finish round"), so
  // a round's last batch stays in view once it's drawn.
  const [selected, setSelected] = useState<number | null>(
    () => (currentRound(initial.rounds) ?? initial.rounds.at(-1))?.number ?? null,
  )
  const [lockedAt, setLockedAt] = useState<Record<string, number>>({})
  const [dialog, setDialog] = useState<'redraw' | 'void' | 'add' | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [drawing, setDrawing] = useState(false)
  const presenterLink = usePresenterLink(eventId)
  const actionsSlot = useContext(TopbarActionsContext)

  const current = currentRound(rounds)
  const shown = rounds.find((round) => round.number === (selected ?? current?.number)) ?? rounds.at(-1)

  const { nudge } = presenterLink
  const onRecord = useCallback(
    (record: StreamRecord) => {
      const changed = (record.payload.event as { round?: number } | undefined)?.round
      if (record.type === 'draw.commit' && typeof changed === 'number') {
        const batch = (record.payload.event as { batch?: number }).batch
        setLockedAt((all) => ({ ...all, [`${changed}/${batch}`]: Date.parse(record.at) }))
      }
      if (record.type.startsWith('draw.') && typeof changed === 'number') void reloadRound(changed)
      else void reloadAll()
      nudge()
    },
    [reloadRound, reloadAll, nudge],
  )
  const connected = useEventStream(eventId, head, onRecord, () => void reloadAll())

  const latest = shown ? latestBatch(shown) : undefined
  const waiting = latest?.status === 'COMMITTED'
  const now = useNow(rounds.some((round) => latestBatch(round)?.status === 'COMMITTED'))

  // If the result is late (a dropped stream), ask for it rather than wait for the reconnect.
  const late = waiting && latest ? now - Date.parse(latest.reveal_at) > LATE_RESULT_MS : false
  useLateResultPoll(late ? shown?.number : undefined, reloadRound)

  const draw = async (round: RoundState) => {
    setDrawing(true)
    setFailure(null)
    try {
      const batch = await drawBatch(eventId, round.number)
      setLockedAt((all) => ({ ...all, [`${batch.round}/${batch.batch}`]: Date.now() }))
      await reloadRound(round.number)
    } catch (error) {
      setFailure(messageOf(error))
    } finally {
      setDrawing(false)
    }
  }

  // Redraws and voids apply to the event's newest batch only: once the next one is locked in,
  // the one before stands.
  const newest = rounds.flatMap((round) => round.batches).at(-1)
  const amendable = latest !== undefined && newest !== undefined && latest.round === newest.round && latest.batch === newest.batch

  const voids = rounds.reduce((sum, round) => sum + round.batches.filter((b) => b.status === 'VOIDED').length, 0)
  const nextNumber = (rounds.at(-1)?.number ?? 0) + 1

  return (
    <div className="console">
      {actionsSlot &&
        createPortal(
          <>
            <PlanBadge event={event} withLimit />
            <Button variant="secondary" size="small" onClick={() => openPresenter(eventId)}>
              <ProjectorIcon />
              Open presenter window
            </Button>
          </>,
          actionsSlot,
        )}
      <nav className="console__rounds" aria-labelledby="rounds-heading">
        <h2 id="rounds-heading" className="label muted">
          Rounds
        </h2>
        <ul>
          {rounds.map((round) => (
            <li key={round.number}>
              <button
                type="button"
                className="round-link"
                aria-current={round.number === shown?.number ? 'true' : undefined}
                onClick={() => setSelected(round.number)}
              >
                <span className="round-link__name">
                  Round {round.number} · {round.prize}
                </span>
                <RoundProgressLine round={round} current={current} />
              </button>
            </li>
          ))}
        </ul>
        {owner && (
          <Button variant="ghost" size="small" onClick={() => setDialog('add')}>
            <PlusIcon />
            Add round
          </Button>
        )}
      </nav>

      <main className="console__main">
        {/* One live region, always present, with a short line per change: not the ticking clock. */}
        <p className="visually-hidden" role="status">
          {announcement(connected, latest)}
        </p>
        {!connected && (
          <p className="console__offline">
            Connection lost. Reconnecting… The result of any batch the server finishes meanwhile shows when it’s back.
          </p>
        )}
        {shown ? (
          <RoundPanel
            eventId={eventId}
            round={shown}
            current={current}
            owner={owner}
            mode={presenterLink.modes[shown.number] ?? shown.reveal_mode}
            onMode={(mode) => presenterLink.changeMode(shown.number, mode)}
            projectorTheme={presenterLink.projectorTheme}
            onProjectorTheme={presenterLink.changeProjectorTheme}
            lockedAt={latest ? lockedAt[`${latest.round}/${latest.batch}`] : undefined}
            now={now}
            presenter={presenterLink.presenter}
            onPresenterNext={presenterLink.next}
            drawing={drawing}
            failure={failure}
            onDraw={() => void draw(shown)}
            onRedraw={() => setDialog('redraw')}
            onVoid={() => setDialog('void')}
            onNext={(number) => setSelected(number)}
            nextRound={rounds.find((round) => round.number > shown.number)?.number}
            amendable={amendable}
          />
        ) : (
          <div className="console__empty">
            <h1 className="heading-1">No rounds yet</h1>
            <p className="muted">Add a round to start drawing.</p>
          </div>
        )}
      </main>

      {dialog === 'redraw' && latest && (
        <RedrawDialog
          eventId={eventId}
          batch={latest}
          onDone={(state) => {
            applyRound(state)
            setDialog(null)
          }}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === 'void' && latest && (
        <VoidDialog
          eventId={eventId}
          batch={latest}
          voids={voids}
          onDone={(state) => {
            applyRound(state)
            setDialog(null)
          }}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === 'add' && (
        <Dialog title="Add a round" icon={<PlusIcon size={24} />} onClose={() => setDialog(null)}>
          <RoundEditor
            eventId={eventId}
            number={nextNumber}
            onSaved={() => {
              setDialog(null)
              void reloadAll()
            }}
            onCancel={() => setDialog(null)}
          />
        </Dialog>
      )}
    </div>
  )
}

function announcement(connected: boolean, latest: Batch | undefined): string {
  if (!connected) return 'Connection lost. Reconnecting.'
  if (!latest) return ''
  if (latest.status === 'COMMITTED') return `Batch ${latest.batch} locked in. Waiting for its random number.`
  if (latest.status === 'VOIDED') return `Batch ${latest.batch} voided.`
  const winners = latest.winners.map((winner) => winner.id).join(', ')
  return `Batch ${latest.batch} drawn: ${winners}.`
}

function RoundProgressLine({ round, current }: { round: RoundState; current: RoundState | undefined }) {
  const progress = progressOf(round, current)
  switch (progress.kind) {
    case 'complete':
      return (
        <span className="round-link__status round-link__status--done">
          <VerifiedIcon />
          {progress.winners} {progress.winners === 1 ? 'winner' : 'winners'} · checked
        </span>
      )
    case 'drawing':
    case 'drawn':
      return (
        <span className="round-link__status round-link__status--active">
          <LockIcon />
          Batch {progress.batch} of {progress.of} · {progress.kind}
        </span>
      )
    case 'ready':
      return (
        <span className="round-link__status round-link__status--active">
          <LockIcon />
          Ready · {progress.of} {progress.of === 1 ? 'batch' : 'batches'}
        </span>
      )
    default:
      return <span className="round-link__status">Not started</span>
  }
}

/** While ``round``'s result is late, asks for it now and then every ``LATE_RESULT_MS``. */
function useLateResultPoll(round: number | undefined, reloadRound: (number: number) => Promise<void>) {
  useEffect(() => {
    if (round === undefined) return
    const ask = () => void reloadRound(round)
    const first = setTimeout(ask, 0)
    const timer = setInterval(ask, LATE_RESULT_MS)
    return () => {
      clearTimeout(first)
      clearInterval(timer)
    }
  }, [round, reloadRound])
}
