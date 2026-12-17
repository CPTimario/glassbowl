import { useCallback, useContext, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Navigate, useParams } from 'react-router'

import {
  auditHead,
  type Batch,
  drawBatch,
  type EventSummary,
  getEvent,
  getRoundState,
  listRounds,
  type RevealMode,
  type RoundState,
} from '../api'
import {
  CheckIcon,
  LockIcon,
  PlusIcon,
  ProjectorIcon,
  RedrawIcon,
  VerifiedIcon,
  VoidIcon,
} from '../components/icons'
import { Button } from '../components/ui/Button'
import { Dialog } from '../components/ui/Dialog'
import { SegmentedControl } from '../components/ui/SegmentedControl'
import { TopbarActionsContext, useCrumb } from '../layouts/crumb'
import { messageOf } from '../lib/errorMessages'
import { useNow } from '../lib/time'
import { openPresenter, type PresenterMessage, type PresenterStatus, presenterChannel } from '../presenter/channel'
import { RoundEditor } from '../setup/RoundEditor'
import { REVEAL_OPTIONS } from '../setup/reveal'

import { BatchTable, CountdownCard, ResultCard } from './BatchViews'
import { canDraw, usePreDrawCheck } from './checks'
import { RedrawDialog, VoidDialog } from './dialogs'
import { PreDrawCheck } from './PreDrawCheck'
import { batchesIn, counting, currentRound, isComplete, latestBatch, progressOf } from './progress'
import { type StreamRecord, useEventStream } from './useEventStream'
import './console.css'

/** After a batch's random number is due, how long to wait for the stream before asking. */
const LATE_RESULT_MS = 5000


const REVEAL_HELP: Record<RevealMode, string> = {
  batch: 'Up to 10 winners per screen; press Next for more.',
  one: 'One winner per screen; press Next for each.',
}

type Loaded = { event: EventSummary; rounds: RoundState[]; head: number }

/** Screens 4.1–4.5: where the operator draws the event's batches, round by round. */
export function ConsolePage() {
  const { eventId = '' } = useParams()
  const [loaded, setLoaded] = useState<Loaded | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  useCrumb(loaded?.event.name)

  const load = useCallback(async () => {
    // The head first: the stream starts after it, so nothing committed while loading is missed.
    const head = await auditHead(eventId)
    const [event, rounds] = await Promise.all([getEvent(eventId), listRounds(eventId)])
    const states = await Promise.all(rounds.map((round) => getRoundState(eventId, round.number)))
    return { event, rounds: states, head: head.seq }
  }, [eventId])

  useEffect(() => {
    let current = true
    load()
      .then((found) => current && setLoaded(found))
      .catch((error: unknown) => current && setFailure(messageOf(error)))
    return () => {
      current = false
    }
  }, [load])

  if (failure) {
    return (
      <main className="page">
        <p role="alert" className="alert">
          The console didn’t load. {failure}
        </p>
      </main>
    )
  }
  if (!loaded) {
    return (
      <main className="page" aria-busy="true">
        <p className="muted">Loading the console…</p>
      </main>
    )
  }
  if (loaded.event.frozen_at === null) return <Navigate to={`/events/${encodeURIComponent(eventId)}`} replace />
  return <Console eventId={eventId} initial={loaded} />
}

function Console({ eventId, initial }: { eventId: string; initial: Loaded }) {
  const { event, head } = initial
  const owner = event.role === 'owner'
  const [rounds, setRounds] = useState(initial.rounds)
  // The round on screen: the one being drawn, until the operator moves on ("Finish round"), so
  // a round's last batch stays in view once it's drawn.
  const [selected, setSelected] = useState<number | null>(
    () => (currentRound(initial.rounds) ?? initial.rounds.at(-1))?.number ?? null,
  )
  const [modes, setModes] = useState<Record<number, RevealMode>>({})
  const modesRef = useRef(modes)
  const [lockedAt, setLockedAt] = useState<Record<string, number>>({})
  const [presenter, setPresenter] = useState<PresenterStatus | null>(null)
  const [dialog, setDialog] = useState<'redraw' | 'void' | 'add' | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [drawing, setDrawing] = useState(false)
  const channel = useRef<BroadcastChannel | null>(null)
  const actionsSlot = useContext(TopbarActionsContext)

  const current = currentRound(rounds)
  const shown = rounds.find((round) => round.number === (selected ?? current?.number)) ?? rounds.at(-1)

  // Reloads overlap (the stream, the late-result poll, a reconnect), and a slow one must not put
  // back a state older than one already shown: each round's newest request wins.
  const requests = useRef(new Map<number, number>())
  const ticket = (number: number) => {
    const next = (requests.current.get(number) ?? 0) + 1
    requests.current.set(number, next)
    return next
  }
  const isNewest = (number: number, issued: number) => requests.current.get(number) === issued

  const replaceRound = useCallback((state: RoundState) => {
    setRounds((all) => {
      const others = all.filter((round) => round.number !== state.number)
      return [...others, state].sort((a, b) => a.number - b.number)
    })
  }, [])

  /** A state the server just sent back (a redraw, a void): it outdates any reload in flight. */
  const applyRound = useCallback(
    (state: RoundState) => {
      ticket(state.number)
      replaceRound(state)
    },
    [replaceRound],
  )

  const reloadRound = useCallback(
    async (number: number) => {
      const issued = ticket(number)
      try {
        const state = await getRoundState(eventId, number)
        if (isNewest(number, issued)) replaceRound(state)
      } catch {
        // The next record, poll or reconnect tries again.
      }
    },
    [eventId, replaceRound],
  )

  const reloadAll = useCallback(async () => {
    try {
      const list = await listRounds(eventId)
      const issued = new Map(list.map((round) => [round.number, ticket(round.number)]))
      const states = await Promise.all(list.map((round) => getRoundState(eventId, round.number)))
      setRounds((all) =>
        states.map((state) =>
          isNewest(state.number, issued.get(state.number)!)
            ? state
            : (all.find((round) => round.number === state.number) ?? state),
        ),
      )
    } catch {
      // The stream's next reconnect tries again.
    }
  }, [eventId])

  const onRecord = useCallback(
    (record: StreamRecord) => {
      const changed = (record.payload.event as { round?: number } | undefined)?.round
      if (record.type === 'draw.commit' && typeof changed === 'number') {
        const batch = (record.payload.event as { batch?: number }).batch
        setLockedAt((all) => ({ ...all, [`${changed}/${batch}`]: Date.parse(record.at) }))
      }
      if (record.type.startsWith('draw.') && typeof changed === 'number') void reloadRound(changed)
      else void reloadAll()
      // The presenter window polls the public views; tell it to look now rather than later.
      channel.current?.postMessage({ type: 'nudge' } satisfies PresenterMessage)
    },
    [reloadRound, reloadAll],
  )
  const connected = useEventStream(eventId, head, onRecord, () => void reloadAll())

  // The presenter window tells the console what it shows.
  useEffect(() => {
    const opened = presenterChannel(eventId)
    channel.current = opened
    if (!opened) return
    let open = false
    opened.onmessage = ({ data }: MessageEvent<PresenterMessage>) => {
      if (data.type === 'status') {
        // A window that just appeared (or this console just loaded) learns the modes picked here.
        if (!open) opened.postMessage({ type: 'reveal-modes', modes: modesRef.current } satisfies PresenterMessage)
        open = true
        setPresenter(data)
      } else if (data.type === 'closed') {
        open = false
        setPresenter(null)
      }
    }
    opened.postMessage({ type: 'ping' } satisfies PresenterMessage)
    return () => {
      opened.close()
      channel.current = null
    }
  }, [eventId])

  const latest = shown ? latestBatch(shown) : undefined
  const waiting = latest?.status === 'COMMITTED'
  const now = useNow(rounds.some((round) => latestBatch(round)?.status === 'COMMITTED'))

  // If the result is late (a dropped stream), ask for it rather than wait for the reconnect.
  const late = waiting && latest ? now - Date.parse(latest.reveal_at) > LATE_RESULT_MS : false
  const lateRound = late ? shown?.number : undefined
  useEffect(() => {
    if (lateRound === undefined) return
    const ask = () => void reloadRound(lateRound)
    const first = setTimeout(ask, 0)
    const timer = setInterval(ask, LATE_RESULT_MS)
    return () => {
      clearTimeout(first)
      clearInterval(timer)
    }
  }, [lateRound, reloadRound])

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

  const presenterNext = () => channel.current?.postMessage({ type: 'next' } satisfies PresenterMessage)

  const changeMode = (round: number, mode: RevealMode) => {
    const next = { ...modes, [round]: mode }
    setModes(next)
    modesRef.current = next
    channel.current?.postMessage({ type: 'reveal-modes', modes: next } satisfies PresenterMessage)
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
          <Button variant="secondary" size="small" onClick={() => openPresenter(eventId)}>
            <ProjectorIcon />
            Open presenter window
          </Button>,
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
            mode={modes[shown.number] ?? shown.reveal_mode}
            onMode={(mode) => changeMode(shown.number, mode)}
            lockedAt={latest ? lockedAt[`${latest.round}/${latest.batch}`] : undefined}
            now={now}
            presenter={presenter}
            onPresenterNext={presenterNext}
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

type PanelProps = {
  eventId: string
  round: RoundState
  current: RoundState | undefined
  owner: boolean
  mode: RevealMode
  onMode: (mode: RevealMode) => void
  lockedAt: number | undefined
  now: number
  presenter: PresenterStatus | null
  onPresenterNext: () => void
  drawing: boolean
  failure: string | null
  onDraw: () => void
  onRedraw: () => void
  onVoid: () => void
  onNext: (number: number) => void
  nextRound: number | undefined
  /** Whether the round's latest batch is the event's newest, so it can still be redrawn or voided. */
  amendable: boolean
}

function RoundPanel(props: PanelProps) {
  const { round, current, mode, onMode } = props
  const batches = batchesIn(round)
  const about = [
    `${round.batch_size} ${round.batch_size === 1 ? 'winner' : 'winners'} per batch`,
    `${batches} ${batches === 1 ? 'batch' : 'batches'}`,
    round.prior_winners === 'EXCLUDE' ? 'earlier winners left out' : 'earlier winners can win again',
  ]
  const started = round.batches.length > 0
  const isCurrent = round.number === current?.number

  return (
    <>
      <div className="console__heading">
        <h1 className="heading-1">
          Round {round.number} · {round.prize}
        </h1>
        <p className="muted">
          {isCurrent && !started
            ? 'Before the first batch, we check that everything can reach everything else. There is no offline mode, so this matters.'
            : about.join(' · ')}
        </p>
      </div>
      {isCurrent && !started ? (
        <FirstBatch {...props} />
      ) : (
        <>
          <RevealMode mode={mode} onMode={onMode} />
          <Drawing {...props} />
        </>
      )}
    </>
  )
}

function RevealMode({ mode, onMode }: { mode: RevealMode; onMode: (mode: RevealMode) => void }) {
  return (
    <div className="reveal-mode">
      <span className="reveal-mode__label" aria-hidden="true">
        Reveal on the projector
      </span>
      <SegmentedControl<RevealMode> label="Reveal on the projector" options={REVEAL_OPTIONS} value={mode} onChange={onMode} />
      <span className="small muted">{REVEAL_HELP[mode]}</span>
    </div>
  )
}

/** Screen 4.1: the pre-draw check before a round's first batch. */
function FirstBatch({ eventId, mode, onMode, drawing, failure, onDraw }: PanelProps) {
  const { results, running, run } = usePreDrawCheck(eventId)
  return (
    <>
      <PreDrawCheck eventId={eventId} results={results} />
      <RevealMode mode={mode} onMode={onMode} />
      {failure && (
        <p role="alert" className="alert">
          {failure}
        </p>
      )}
      <div className="console__actions">
        <Button disabled={running || drawing || !canDraw(results)} aria-busy={drawing || undefined} onClick={onDraw}>
          <LockIcon size={20} />
          Lock in and draw batch 1
        </Button>
        <Button variant="ghost" disabled={running} onClick={run}>
          <RedrawIcon />
          Run the checks again
        </Button>
      </div>
    </>
  )
}

/** Screens 4.2 and 4.3: drawing the round's batches, then its results. */
function Drawing(props: PanelProps) {
  const { round, current, owner, lockedAt, now, presenter, drawing, failure } = props
  const latest = latestBatch(round)
  const waiting = latest?.status === 'COMMITTED'
  const revealed = latest?.status === 'REVEALED' ? latest : undefined
  const complete = isComplete(round)
  const nextBatch = counting(round).length + 1
  const blocked = !complete && current && round.number !== current.number
  const next = props.nextRound

  return (
    <>
      {failure && (
        <p role="alert" className="alert">
          {failure}
        </p>
      )}
      <div className="console__actions">
        {blocked ? (
          <p className="muted">Finish round {current.number} first: rounds are drawn in order.</p>
        ) : waiting && latest ? (
          <Button disabled aria-busy="true">
            <LockIcon size={20} />
            Drawing batch {latest.batch}…
          </Button>
        ) : complete ? (
          next !== undefined ? (
            <Button onClick={() => props.onNext(next)}>
              <CheckIcon />
              Finish round {round.number}
            </Button>
          ) : (
            <p className="console__done">
              <VerifiedIcon size={20} />
              Every round is drawn.
            </p>
          )
        ) : (
          <Button disabled={drawing} aria-busy={drawing || undefined} onClick={props.onDraw}>
            <LockIcon size={20} />
            Lock in and draw batch {nextBatch}
          </Button>
        )}
        {revealed && props.amendable && (
          <Button variant="ghost" onClick={props.onRedraw}>
            <RedrawIcon />
            Redraw a no-show
          </Button>
        )}
        {owner && latest && latest.status !== 'VOIDED' && props.amendable && !(waiting && now >= Date.parse(latest.reveal_at)) && (
          <Button variant={waiting ? 'danger' : 'danger-ghost'} onClick={props.onVoid}>
            <VoidIcon size={20} />
            Void batch {latest.batch}
          </Button>
        )}
      </div>
      {waiting && latest && <CountdownCard batch={latest} lockedAt={lockedAt} now={now} />}
      {revealed && <ResultCard batch={revealed} presenter={presenter} onPresenterNext={props.onPresenterNext} />}
      {latest?.status === 'VOIDED' && <VoidedNote batch={latest} />}
      {round.batches.length > 0 && <BatchTable batches={round.batches} now={now} />}
    </>
  )
}

function VoidedNote({ batch }: { batch: Batch }) {
  return (
    <p className="callout">
      Batch {batch.batch} was voided{batch.void_reason ? `: ${batch.void_reason}` : ''}. It stays in the record;
      drawing again locks in a new batch to a new random number.
    </p>
  )
}
