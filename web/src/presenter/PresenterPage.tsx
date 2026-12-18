import { type ComponentProps, useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from 'react'
import { useParams } from 'react-router'

import { apiUrl, type RevealMode } from '../api'
import { useNow } from '../lib/time'
import { auditPath } from '../paths'
import { type PublicIndex, publicEvent } from '../public/publicApi'
import { usePublicState } from '../public/usePublicState'

import { projectorClass, savedProjectorTheme } from './channel'
import { BetweenScreen, CountdownScreen, Message, Stage, VoidScreen, WinnersScreen } from './Screens'
import { initialShow, showReducer } from './show'
import { useConsoleLink } from './useConsoleLink'
import { useOperatorView } from './useOperatorView'
import { usePresenterControls } from './usePresenterControls'
import { type View, viewOf } from './view'
import './presenter.css'

/** How long the keyboard hint stays up, unless the window goes full screen first. */
const HINT_MS = 10000
/** How long a new version waits for its labels before going on screen without them. */
const LABEL_WAIT_MS = 2000

/** The presenter window (issue #21): what the room sees on the projector. It shows only results
 * that are already public, polled from the public views; the countdown to the random number is
 * the drumroll, and the reveal animation is cosmetic. The operator presses Next in the console,
 * or on the projector's keyboard or clicker, to step through the winners. The console says how
 * each round is revealed and nudges the window when its stream brings news. */
export function PresenterPage() {
  const { eventId = '' } = useParams()
  const live = usePublicState(eventId)
  const rounds = useMemo(() => live.index?.rounds.map((r) => r.round) ?? [], [live.index])
  const operator = useOperatorView(eventId, live.index?.version ?? null, rounds)
  const [overrides, setOverrides] = useState<Record<number, RevealMode>>({})
  const [theme, setTheme] = useState(() => savedProjectorTheme(eventId))

  // A new public version goes on screen once its labels are in (signed in), so winners don't
  // appear as bare IDs and then change; if they're slow, after LABEL_WAIT_MS without them.
  const [gaveUp, setGaveUp] = useState<number | null>(null)
  const pending = live.index?.version ?? null
  const ready =
    pending !== null && (operator.denied || (operator.version ?? -1) >= pending || gaveUp === pending)
  useEffect(() => {
    if (pending === null || ready) return
    const timer = setTimeout(() => setGaveUp(pending), LABEL_WAIT_MS)
    return () => clearTimeout(timer)
  }, [pending, ready])

  // Each index that's ready moves the show on; done while rendering, so the screen never lags.
  const [show, dispatch] = useReducer(showReducer, initialShow)
  const [fed, setFed] = useState<PublicIndex | null>(null)
  if (ready && live.index !== fed) {
    setFed(live.index)
    if (live.index) dispatch({ type: 'index', batches: live.index.batches })
  }

  const shown = viewOf({
    index: fed,
    results: live.results,
    show,
    modeOf: (round) => overrides[round] ?? operator.modes[round] ?? 'batch',
    labels: operator.labels,
  })
  const counting = shown.view.kind === 'countdown'
  const now = useNow(counting) + live.skew
  const { setFast, poke } = live
  useEffect(() => setFast(counting), [counting, setFast])

  // Next and Back name the batch they're for, so a quick double press can't skip one.
  const onScreen = show.current
  const pressing = useRef({ key: onScreen, screens: shown.screens })
  // A layout effect: set while committing, before any key or message can arrive for the screen.
  useLayoutEffect(() => {
    pressing.current = { key: onScreen, screens: shown.screens }
  }, [onScreen, shown.screens])
  const next = useCallback(() => dispatch({ type: 'next', ...pressing.current }), [])
  const previous = useCallback(() => dispatch({ type: 'previous', ...pressing.current }), [])

  useConsoleLink(
    eventId,
    { online: live.online, showing: shown.showing, more: shown.more },
    { onModes: setOverrides, onTheme: setTheme, onNext: next, onNudge: poke },
  )
  const onClick = usePresenterControls(next, previous)

  const hint = useHint()
  const checkUrl = `${window.location.origin}${auditPath(eventId)}`
  const brand = useBrand(eventId)
  const stage = { name: operator.name, online: live.online, checkUrl, theme, ...brand }

  return (
    // The keyboard does the same (usePresenterControls).
    // oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
    <div className="present-root" onClick={onClick}>
      <Screen missing={live.missing} view={shown.view} stage={stage} now={now} />
      {hint && (
        <p className={`present-hint ${projectorClass(theme)}`}>
          Press F for full screen · Space or → for the next winners · ← to go back
        </p>
      )}
    </div>
  )
}

/** What every screen's stage shows: the event, the connection, the audit link and the brand. */
type StageProps = Omit<ComponentProps<typeof Stage>, 'pool' | 'resting' | 'strip' | 'children'>

/** The screen for what the window has to show, on its stage. */
function Screen({ missing, view, stage, now }: { missing: boolean; view: View; stage: StageProps; now: number }) {
  if (missing) {
    return (
      <Stage {...stage} pool="void">
        <Message>This presenter link doesn’t match an event. Open it from the event’s console.</Message>
      </Stage>
    )
  }
  switch (view.kind) {
    case 'loading':
      return (
        <Stage {...stage} pool="between">
          <Message>{stage.online ? 'Loading the draw…' : 'Glassbowl can’t be reached yet. Trying again…'}</Message>
        </Stage>
      )
    case 'between':
      return (
        <Stage {...stage} pool="between" resting>
          <BetweenScreen eyebrow={view.eyebrow} headline={view.headline} checkUrl={stage.checkUrl} />
        </Stage>
      )
    case 'countdown':
      return (
        <Stage {...stage} pool="countdown" strip={{ kind: 'locked', fingerprint: view.fingerprint }}>
          <CountdownScreen {...view} left={(view.revealAt - now) / 1000} />
        </Stage>
      )
    case 'winners':
      return (
        <Stage {...stage} pool="winners" strip={{ kind: 'verified' }}>
          <WinnersScreen {...view} />
        </Stage>
      )
    case 'void':
      return (
        <Stage {...stage} pool="void" strip={{ kind: 'void' }}>
          <VoidScreen {...view} />
        </Stage>
      )
  }
}

/** Whether to show the keyboard hint: for a while after the window opens, and not in full screen. */
function useHint(): boolean {
  const [hint, setHint] = useState(true)
  useEffect(() => {
    const timer = setTimeout(() => setHint(false), HINT_MS)
    const onChange = () => {
      if (document.fullscreenElement) setHint(false)
    }
    document.addEventListener('fullscreenchange', onChange)
    return () => {
      clearTimeout(timer)
      document.removeEventListener('fullscreenchange', onChange)
    }
  }, [])
  return hint
}

/** The organiser's logo (paid plans) or the "Powered by Glassbowl" badge (Free), from the
 * event's public details. Neither until they load, so a paid event never flashes the badge. */
function useBrand(eventId: string): { logo: string | null; badge: boolean } {
  const [brand, setBrand] = useState<{ logo: string | null; badge: boolean }>({ logo: null, badge: false })
  useEffect(() => {
    let current = true
    publicEvent(eventId)
      .then((about) => current && setBrand({ logo: about.logo && apiUrl(about.logo), badge: about.badge }))
      .catch(() => undefined) // the mark stays; the draw doesn't depend on it
    return () => {
      current = false
    }
  }, [eventId])
  return brand
}
