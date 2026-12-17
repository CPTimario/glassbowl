import { useCallback, useRef, useState } from 'react'

import { getRoundState, listRounds, type RoundState } from '../api'

/** The event's rounds as the console shows them, kept fresh by reloads.
 *
 * Reloads overlap (the stream, the late-result poll, a reconnect), and a slow one must not put
 * back a state older than one already shown: each round's newest request wins. */
export function useRoundStates(eventId: string, initial: RoundState[]) {
  const [rounds, setRounds] = useState(initial)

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

  return { rounds, applyRound, reloadRound, reloadAll }
}
