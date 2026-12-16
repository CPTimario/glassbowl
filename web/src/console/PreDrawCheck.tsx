import type { ReactNode } from 'react'

import { ProjectorIcon, VerifiedIcon, WarningIcon } from '../components/icons'
import { Button } from '../components/ui/Button'
import { openPresenter } from '../presenter/channel'

import type { Check, CheckResults } from './checks'

/** Screen 4.1's check list. */
export function PreDrawCheck({ eventId, results }: { eventId: string; results: CheckResults }) {
  return (
    <ul className="checks" aria-label="Pre-draw check" aria-live="polite">
      <CheckRow check={results.device} />
      <CheckRow check={results.beacon} />
      <CheckRow
        check={results.presenter}
        action={
          results.presenter.outcome === 'warning' && (
            <Button variant="secondary" size="small" onClick={() => openPresenter(eventId)}>
              <ProjectorIcon />
              Open presenter window
            </Button>
          )
        }
      />
    </ul>
  )
}

function CheckRow({ check, action }: { check: Check; action?: ReactNode }) {
  return (
    <li className={`check check--${check.outcome}`}>
      <span className="check__icon">
        {check.outcome === 'ok' ? <VerifiedIcon size={24} /> : check.outcome === 'warning' ? <WarningIcon /> : null}
      </span>
      <div className="check__text">
        <p className="check__title">{check.title}</p>
        {check.detail && <p className="small muted">{check.detail}</p>}
      </div>
      {action}
    </li>
  )
}
