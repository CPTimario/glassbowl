import { useEffect, useRef } from 'react'

import type { RevealMode } from '../api'
import type { Theme } from '../theme/theme'
import { type PresenterMessage, type PresenterStatus, presenterChannel } from './channel'

type ConsoleHandlers = {
  onModes: (modes: Record<number, RevealMode>) => void
  onTheme: (theme: Theme) => void
  onNext: () => void
  onNudge: () => void
}

/** The presenter window's side of the channel to the console: tells it what's on screen (when
 * the window opens, when asked, and whenever that changes) and hands on what the console says. */
export function useConsoleLink(
  eventId: string,
  status: Omit<PresenterStatus, 'type'>,
  { onModes, onTheme, onNext, onNudge }: ConsoleHandlers,
) {
  // Compared as JSON, so a status that says the same thing isn't sent again.
  const statusJson = JSON.stringify({ type: 'status', ...status } satisfies PresenterStatus)
  const sent = useRef(statusJson)
  const channel = useRef<BroadcastChannel | null>(null)

  useEffect(() => {
    const opened = presenterChannel(eventId)
    channel.current = opened
    if (!opened) return
    const say = (message: PresenterMessage) => opened.postMessage(message)
    opened.onmessage = ({ data }: MessageEvent<PresenterMessage>) => {
      if (data.type === 'ping') say(JSON.parse(sent.current) as PresenterStatus)
      else if (data.type === 'reveal-modes') onModes(data.modes)
      else if (data.type === 'projector-theme') onTheme(data.theme)
      else if (data.type === 'next') onNext()
      else if (data.type === 'nudge') onNudge()
    }
    const closing = () => say({ type: 'closed' })
    window.addEventListener('pagehide', closing)
    return () => {
      window.removeEventListener('pagehide', closing)
      closing()
      opened.close()
      channel.current = null
    }
  }, [eventId, onModes, onTheme, onNext, onNudge])
  // Runs after the channel opens, on mount too: that's the "I'm open" message.
  useEffect(() => {
    sent.current = statusJson
    channel.current?.postMessage(JSON.parse(statusJson) as PresenterStatus)
  }, [statusJson])
}
