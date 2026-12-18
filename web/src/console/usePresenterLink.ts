import { useCallback, useEffect, useRef, useState } from 'react'

import type { RevealMode } from '../api'
import {
  type PresenterMessage,
  type PresenterStatus,
  presenterChannel,
  saveProjectorTheme,
  savedProjectorTheme,
} from '../presenter/channel'
import type { Theme } from '../theme/theme'

/** The console's side of the channel to the presenter window: what the window says it shows
 * (``null`` while none is open), the reveal modes picked here this session, the projector's
 * colours, and the messages the console sends it. */
export function usePresenterLink(eventId: string) {
  const [presenter, setPresenter] = useState<PresenterStatus | null>(null)
  const [modes, setModes] = useState<Record<number, RevealMode>>({})
  const modesRef = useRef(modes)
  const [projectorTheme, setProjectorTheme] = useState<Theme>(() => savedProjectorTheme(eventId))
  const themeRef = useRef(projectorTheme)
  const channel = useRef<BroadcastChannel | null>(null)

  useEffect(() => {
    const opened = presenterChannel(eventId)
    channel.current = opened
    if (!opened) return
    let open = false
    opened.onmessage = ({ data }: MessageEvent<PresenterMessage>) => {
      if (data.type === 'status') {
        // A window that just appeared (or this console just loaded) learns the modes picked here.
        if (!open) {
          opened.postMessage({ type: 'reveal-modes', modes: modesRef.current } satisfies PresenterMessage)
          opened.postMessage({ type: 'projector-theme', theme: themeRef.current } satisfies PresenterMessage)
        }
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

  const send = useCallback((message: PresenterMessage) => channel.current?.postMessage(message), [])

  const changeMode = (round: number, mode: RevealMode) => {
    const next = { ...modes, [round]: mode }
    setModes(next)
    modesRef.current = next
    send({ type: 'reveal-modes', modes: next })
  }

  const changeProjectorTheme = (theme: Theme) => {
    setProjectorTheme(theme)
    themeRef.current = theme
    saveProjectorTheme(eventId, theme)
    send({ type: 'projector-theme', theme })
  }

  /** The operator pressed Next: the window shows its next screen of winners. */
  const next = () => send({ type: 'next' })

  /** The window polls the public views; this tells it to look now rather than later. */
  const nudge = useCallback(() => send({ type: 'nudge' }), [send])

  return { presenter, modes, changeMode, projectorTheme, changeProjectorTheme, next, nudge }
}
