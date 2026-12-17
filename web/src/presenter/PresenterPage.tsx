import { type MouseEvent, useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from 'react'
import { useParams } from 'react-router'

import { apiUrl, type RevealMode } from '../api'
import { useNow } from '../console/time'
import { auditPath, type PresenterMessage, type PresenterStatus, presenterChannel } from './channel'
import { type PublicIndex, publicEvent } from '../public/publicApi'
import { BetweenScreen, CountdownScreen, Message, Stage, VoidScreen, WinnersScreen } from './Screens'
import { initialShow, showReducer } from './show'
import { useOperatorView } from './useOperatorView'
import { usePublicState } from '../public/usePublicState'
import { viewOf } from './view'
import './presenter.css'

const NEXT_KEYS = new Set([' ', 'Enter', 'ArrowRight', 'ArrowDown', 'PageDown', 'n', 'N'])
const PREVIOUS_KEYS = new Set(['ArrowLeft', 'ArrowUp', 'PageUp'])
/** How long the keyboard hint stays up, unless the window goes full screen first. */
const HINT_MS = 10000
/** How long a new version waits for its labels before going on screen without them. */
const LABEL_WAIT_MS = 2000
/** A click this soon after the window came to the front was the click that brought it. */
const FOCUS_CLICK_MS = 500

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

  // Tell the console what's on screen: when it opens, when asked, and whenever that changes.
  const statusJson = JSON.stringify({
    type: 'status',
    online: live.online,
    showing: shown.showing,
    more: shown.more,
  } satisfies PresenterStatus)
  const status = useRef(statusJson)
  const channel = useRef<BroadcastChannel | null>(null)
  useEffect(() => {
    const opened = presenterChannel(eventId)
    channel.current = opened
    if (!opened) return
    const say = (message: PresenterMessage) => opened.postMessage(message)
    opened.onmessage = ({ data }: MessageEvent<PresenterMessage>) => {
      if (data.type === 'ping') say(JSON.parse(status.current) as PresenterStatus)
      else if (data.type === 'reveal-modes') setOverrides(data.modes)
      else if (data.type === 'next') next()
      else if (data.type === 'nudge') poke()
    }
    const closing = () => say({ type: 'closed' })
    window.addEventListener('pagehide', closing)
    return () => {
      window.removeEventListener('pagehide', closing)
      closing()
      opened.close()
      channel.current = null
    }
  }, [eventId, next, poke])
  // Runs after the channel opens, on mount too: that's the "I'm open" message.
  useEffect(() => {
    status.current = statusJson
    channel.current?.postMessage(JSON.parse(statusJson) as PresenterStatus)
  }, [statusJson])

  // The keyboard and clickers (which send Page Down / Page Up or the arrows); F for full screen.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return
      if (NEXT_KEYS.has(event.key)) next()
      else if (PREVIOUS_KEYS.has(event.key)) previous()
      else if (event.key === 'f' || event.key === 'F') toggleFullscreen()
      else return
      event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [next, previous])

  // A click is Next too, for a mouse on the projector's computer; but not the click that brings
  // the window to the front, nor one on the audit link.
  const focusedAt = useRef(0)
  useEffect(() => {
    const onFocus = () => {
      focusedAt.current = Date.now()
    }
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [])
  const onClick = (event: MouseEvent) => {
    if ((event.target as Element).closest('a')) return
    if (Date.now() - focusedAt.current < FOCUS_CLICK_MS) return
    next()
  }

  const hint = useHint()
  const checkUrl = `${window.location.origin}${auditPath(eventId)}`
  const brand = useBrand(eventId)
  const stage = { name: operator.name, online: live.online, checkUrl, ...brand }
  const view = shown.view

  let screen
  if (live.missing) {
    screen = (
      <Stage {...stage} pool="void">
        <Message>This presenter link doesn’t match an event. Open it from the event’s console.</Message>
      </Stage>
    )
  } else if (view.kind === 'loading') {
    screen = (
      <Stage {...stage} pool="between">
        <Message>{live.online ? 'Loading the draw…' : 'Glassbowl can’t be reached yet. Trying again…'}</Message>
      </Stage>
    )
  } else if (view.kind === 'between') {
    screen = (
      <Stage {...stage} pool="between" resting>
        <BetweenScreen eyebrow={view.eyebrow} headline={view.headline} checkUrl={checkUrl} />
      </Stage>
    )
  } else if (view.kind === 'countdown') {
    screen = (
      <Stage {...stage} pool="countdown" strip={{ kind: 'locked', fingerprint: view.fingerprint }}>
        <CountdownScreen {...view} left={(view.revealAt - now) / 1000} />
      </Stage>
    )
  } else if (view.kind === 'winners') {
    screen = (
      <Stage {...stage} pool="winners" strip={{ kind: 'verified' }}>
        <WinnersScreen {...view} />
      </Stage>
    )
  } else {
    screen = (
      <Stage {...stage} pool="void" strip={{ kind: 'void' }}>
        <VoidScreen {...view} />
      </Stage>
    )
  }

  return (
    // The keyboard does the same (see above).
    // oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
    <div className="present-root" onClick={onClick}>
      {screen}
      {hint && (
        <p className="present-hint projector">
          Press F for full screen · Space or → for the next winners · ← to go back
        </p>
      )}
    </div>
  )
}

function toggleFullscreen() {
  if (document.fullscreenElement) void document.exitFullscreen().catch(() => {})
  else void document.documentElement.requestFullscreen?.().catch(() => {})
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
