import { type ReactNode, useEffect, useState } from 'react'

import { type EntryPage, listEntries } from '../api'
import { SearchField } from '../components/ui/TextField'

const PAGE = 50
const TYPING_PAUSE_MS = 250

/** The entry list as the draw uses it, searchable by ID or name. ``actions`` sit beside the
 * search box. */
export function EntryTable({ eventId, actions }: { eventId: string; actions?: ReactNode }) {
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState<EntryPage | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const timer = setTimeout(() => setSearch(query.trim()), TYPING_PAUSE_MS)
    return () => clearTimeout(timer)
  }, [query])

  useEffect(() => {
    let current = true
    listEntries(eventId, { limit: PAGE, q: search })
      .then((found) => {
        if (!current) return
        setPage(found)
        setFailed(false)
      })
      .catch(() => current && setFailed(true))
    return () => {
      current = false
    }
  }, [eventId, search])

  return (
    <>
      <div className="entry-actions">
        <div className="entry-actions__search">
          <SearchField
            label="Search entries"
            hideLabel
            placeholder="Search by ID or name"
            value={query}
            onChange={(change) => setQuery(change.target.value)}
          />
        </div>
        {actions}
      </div>
      {failed ? (
        <p role="alert" className="alert">
          The entries didn’t load. Reload the page to try again.
        </p>
      ) : (
        <div className="table" aria-busy={page === null || undefined}>
          <table>
            <caption className="visually-hidden">Entries</caption>
            <thead>
              <tr>
                <th scope="col">ID</th>
                <th scope="col">Name</th>
                <th scope="col">Row in file</th>
              </tr>
            </thead>
            <tbody>
              {page?.entries.map((entry) => (
                <tr key={entry.position}>
                  <td>{entry.id}</td>
                  <td className="table__text">{entry.label}</td>
                  <td>{entry.row}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="table__footer" aria-live="polite">
            {page === null
              ? 'Loading…'
              : page.total === 0
                ? search
                  ? `No entries match “${search}”.`
                  : 'No entries yet.'
                : `Showing ${page.entries.length} of ${page.total}${search ? ` matching “${search}”` : ''}${
                    page.entries.length < page.total ? ' · search to find the rest' : ''
                  }`}
          </p>
        </div>
      )}
    </>
  )
}
