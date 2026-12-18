import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'

import { ApiError, type Duplicate, importUpload, inspectUpload } from '../api'
import { FileIcon, InfoIcon } from '../components/icons'
import { SelectField } from '../components/ui/TextField'
import { messageOf } from '../lib/errorMessages'

import { useSetup } from './context'
import { autoId, autoIdRange, looksPersonal } from './ids'
import { setupPath } from './steps'
import { StepPage } from './StepPage'

const NONE = ''
const PREVIEW_ROWS = 4

const ID_HEADER = /^(id|ticket|ticket ?(no|number|#)|number|no\.?)$/i
const NAME_HEADER = /name/i

/** A first guess at the ID and name columns, from their headers. */
const guess = (headers: string[], pattern: RegExp) => headers.find((header) => pattern.test(header)) ?? NONE

/** Screen 3.4: pick the ID and name columns of an uploaded CSV or Excel file. */
export function ColumnsStep() {
  const { event, upload, setUpload, setAutoIds } = useSetup()
  const navigate = useNavigate()
  const headers = upload?.inspection.headers ?? []
  const [idColumn, setIdColumn] = useState(() => guess(headers, ID_HEADER))
  const [labelColumn, setLabelColumn] = useState(() => guess(headers, NAME_HEADER))
  const [failure, setFailure] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  if (!upload) return <Navigate to={setupPath(event.id, 'entries')} replace />
  const { file, inspection } = upload

  const changeSheet = async (sheet: string) => {
    setBusy(true)
    setFailure(null)
    try {
      const next = await inspectUpload(event.id, file, sheet)
      setUpload({ file, inspection: next })
      if (!next.headers.includes(idColumn)) setIdColumn(guess(next.headers, ID_HEADER))
      if (!next.headers.includes(labelColumn)) setLabelColumn(guess(next.headers, NAME_HEADER))
    } catch (error) {
      setFailure(error)
    } finally {
      setBusy(false)
    }
  }

  const importFile = async () => {
    setBusy(true)
    setFailure(null)
    try {
      const summary = await importUpload(event.id, file, {
        id_column: idColumn || null,
        label_column: labelColumn || null,
        sheet: inspection.sheet,
      })
      setAutoIds(summary.auto_ids)
      navigate(setupPath(event.id, 'check'))
    } catch (error) {
      setFailure(error)
      setBusy(false)
    }
  }

  const options = headers.map((header) => ({ value: header, label: header }))
  const duplicates = failure instanceof ApiError && failure.code === 'duplicate_ids' ? duplicatesOf(failure) : null
  const rows = inspection.rows
  const idValues = inspection.preview.map((cells) => cells[headers.indexOf(idColumn)] ?? '')
  const personalId = idColumn !== NONE && looksPersonal(idColumn, idValues)

  return (
    <StepPage
      step="columns"
      eventId={event.id}
      title="Choose what people see"
      intro="Pick the column that names each entry. Everything else stays private: stored and fingerprinted, never shown."
      error={failure && !duplicates ? messageOf(failure) : null}
      busy={busy}
      back={setupPath(event.id, 'entries')}
      onContinue={() => void importFile()}
    >
      <div className="file-chip">
        <FileIcon />
        <span className="file-chip__name">
          {file.name}
          {inspection.sheet && ` · sheet “${inspection.sheet}”`} · {rows} {rows === 1 ? 'row' : 'rows'}
        </span>
        <Link to={setupPath(event.id, 'entries')}>Change file</Link>
      </div>
      <div className="setup__row setup__row--columns">
        <SelectField
          label="Public ID column"
          value={idColumn}
          options={[{ value: NONE, label: `None: give IDs ${autoIdRange(rows)}` }, ...options]}
          helper={
            idColumn
              ? 'Each ID must be unique. People use it to find themselves in the results.'
              : guess(headers, ID_HEADER) === NONE
                ? 'Your file has no ID column, so we number the rows in file order.'
                : 'We number the rows in file order.'
          }
          onChange={(change) => {
            setIdColumn(change.target.value)
            setFailure(null) // a duplicates list was about the column chosen before
          }}
        />
        <SelectField
          label="Name shown on screen"
          value={labelColumn}
          options={[{ value: NONE, label: 'None: show the ID only' }, ...options]}
          helper="Optional. Shown next to the ID when someone wins."
          onChange={(change) => setLabelColumn(change.target.value)}
        />
        {inspection.sheets.length > 1 && (
          <SelectField
            label="Sheet"
            value={inspection.sheet ?? ''}
            options={inspection.sheets.map((sheet) => ({ value: sheet, label: sheet }))}
            disabled={busy}
            onChange={(change) => void changeSheet(change.target.value)}
          />
        )}
      </div>
      {personalId && (
        <p className="callout" role="status">
          <InfoIcon />
          <span>
            “{idColumn}” looks like it holds names, emails or phone numbers. The ID column is published on the public
            record for anyone to see, and can’t be removed later. Choose another column, or None to number the rows.
          </span>
        </p>
      )}
      {duplicates && <DuplicateList duplicates={duplicates} />}
      <div className="table">
        <table>
          <caption className="visually-hidden">The first rows of your file, and what each column is for</caption>
          <thead>
            <tr>
              {!idColumn && (
                <th scope="col">
                  ID (new)
                  <RoleBadge role="id" />
                </th>
              )}
              {headers.map((header) => (
                <th key={header} scope="col">
                  {header}
                  <RoleBadge role={header === idColumn ? 'id' : header === labelColumn ? 'shown' : 'private'} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {inspection.preview.slice(0, PREVIEW_ROWS).map((cells, index) => (
              <tr key={index}>
                {!idColumn && <td>{autoId(index + 1, rows)}</td>}
                {headers.map((header, column) => (
                  <td
                    key={header}
                    className={header === idColumn ? 'table__strong' : header === labelColumn ? 'table__text' : ''}
                  >
                    {cells[column]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="table__footer">
          Showing {Math.min(PREVIEW_ROWS, inspection.preview.length)} of {rows}
        </p>
      </div>
    </StepPage>
  )
}

const ROLES = {
  id: { label: 'Public ID', className: 'badge--outline' },
  shown: { label: 'Shown', className: 'badge--shown' },
  private: { label: 'Private', className: 'badge--private' },
} as const

function RoleBadge({ role }: { role: keyof typeof ROLES }) {
  const { label, className } = ROLES[role]
  return (
    <span className="table__role">
      <span className={`badge badge--tiny ${className}`}>{label}</span>
    </span>
  )
}

function duplicatesOf(error: ApiError): Duplicate[] {
  const found = (error.details as { duplicates?: Duplicate[] } | undefined)?.duplicates
  return Array.isArray(found) ? found : []
}

const SHOWN_DUPLICATES = 5

/** The IDs that appear more than once, with the rows to fix in the file. */
function DuplicateList({ duplicates }: { duplicates: Duplicate[] }) {
  const shown = duplicates.slice(0, SHOWN_DUPLICATES)
  const more = duplicates.length - shown.length
  return (
    <div role="alert" className="setup__problem">
      <p className="alert">
        Some IDs appear more than once. Each entry needs its own ID: fix these rows in
        your file and upload it again, or let us number the rows instead.
      </p>
      <ul>
        {shown.map((duplicate) => (
          <li key={duplicate.id}>
            <strong>{duplicate.id}</strong> on rows {duplicate.rows.join(', ')}
          </li>
        ))}
        {more > 0 && <li>and {more} more</li>}
      </ul>
    </div>
  )
}
