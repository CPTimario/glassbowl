/** The app's own paths for an event, as ``routes.tsx`` declares them. */

export const eventPath = (eventId: string) => `/events/${encodeURIComponent(eventId)}`

export const consolePath = (eventId: string) => `${eventPath(eventId)}/console`

/** The presenter window (issue #21). */
export const presenterPath = (eventId: string) => `${eventPath(eventId)}/present`

/** The event's public audit page (#22), where anyone can check every draw. */
export const auditPath = (eventId: string) => `/v/${encodeURIComponent(eventId)}`
