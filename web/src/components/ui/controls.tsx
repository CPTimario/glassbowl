import { type InputHTMLAttributes, type ReactNode, useRef, useState } from 'react'

import { InfoIcon, TickIcon, UploadIcon } from '../icons'

type CheckProps = { children: ReactNode } & Omit<InputHTMLAttributes<HTMLInputElement>, 'type'>

/** An on/off switch: a checkbox underneath, so it's announced and keyed as one. */
export function Toggle({ children, ...input }: CheckProps) {
  return (
    <label className="toggle">
      <input type="checkbox" role="switch" {...input} />
      <span className="toggle__track" aria-hidden="true" />
      <span>{children}</span>
    </label>
  )
}

export function Checkbox({ children, ...input }: CheckProps) {
  return (
    <label className="checkbox">
      <input type="checkbox" {...input} />
      <span className="checkbox__box" aria-hidden="true">
        <TickIcon />
      </span>
      <span>{children}</span>
    </label>
  )
}

/** A note on a tinted panel, with the info icon. */
export function Callout({ children }: { children: ReactNode }) {
  return (
    <div className="callout">
      <InfoIcon />
      <p>{children}</p>
    </div>
  )
}

export function StatCard({
  label,
  value,
  note,
  tone,
  icon,
}: {
  label: string
  value: ReactNode
  note?: ReactNode
  tone?: 'verified' | 'warning'
  icon?: ReactNode
}) {
  return (
    <div className="stat">
      <p className="label muted">{label}</p>
      <p className={tone ? `stat__value stat__value--${tone}` : 'stat__value'}>
        {icon}
        {value}
      </p>
      {note && <p className="stat__note">{note}</p>}
    </div>
  )
}

/** Drop a file here or choose one. Calls ``onFile`` with the file either way. */
export function DropZone({
  accept,
  note,
  onFile,
  disabled,
}: {
  accept: string
  note: string
  onFile: (file: File) => void
  disabled?: boolean
}) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  return (
    <div
      className={over ? 'dropzone dropzone--over' : 'dropzone'}
      onDragOver={(event) => {
        event.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault()
        setOver(false)
        const file = event.dataTransfer.files[0]
        if (file && !disabled) onFile(file)
      }}
    >
      <UploadIcon />
      <p className="dropzone__title">Drop a file here, or choose one</p>
      <p className="dropzone__note">{note}</p>
      <label className="button button--secondary button--small">
        Choose a file
        <input
          ref={input}
          type="file"
          accept={accept}
          disabled={disabled}
          onChange={(event) => {
            const file = event.target.files?.[0]
            if (file) onFile(file)
            event.target.value = '' // choosing the same file again still fires
          }}
        />
      </label>
    </div>
  )
}
