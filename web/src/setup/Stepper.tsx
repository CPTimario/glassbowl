import { Link } from 'react-router'

import { TickIcon } from '../components/icons'

import { STEPS, type StepPath, setupPath } from './steps'

/** Where the organiser is in setup. Steps before this one are done and link back. */
export function Stepper({ current, eventId }: { current: StepPath; eventId?: string }) {
  const at = STEPS.findIndex((step) => step.path === current)
  return (
    <nav aria-label="Setup steps">
      <ol className="stepper">
        {STEPS.map((step, index) => {
          const done = index < at
          const state = done ? 'done' : index === at ? 'current' : 'next'
          const marker = (
            <>
              <span className="stepper__marker">{done ? <TickIcon /> : index + 1}</span>
              <span className="stepper__name">
                {step.name}
                {done && <span className="visually-hidden"> (done)</span>}
              </span>
            </>
          )
          return (
            <li
              key={step.path}
              className={`stepper__step stepper__step--${state}`}
              aria-current={index === at ? 'step' : undefined}
            >
              {done && eventId ? <Link to={setupPath(eventId, step.path)}>{marker}</Link> : marker}
              {index < STEPS.length - 1 && (
                <span className="stepper__line" aria-hidden="true">
                  —
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
