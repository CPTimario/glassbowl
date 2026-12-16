import { useId } from 'react'

type Option<T extends string> = { value: T; label: string }

/** A choice between a few options, shown side by side: a radio group underneath, so arrow keys
 * move between options and screen readers announce it as one. */
export function SegmentedControl<T extends string>({
  label,
  options,
  value,
  onChange,
  name,
}: {
  /** Names the group for screen readers. */
  label: string
  options: readonly Option<T>[]
  value: T
  onChange: (value: T) => void
  name?: string
}) {
  const generated = useId()
  const group = name ?? generated
  return (
    <fieldset className="segmented" aria-label={label}>
      {options.map((option) => (
        <label key={option.value} className="segmented__option">
          <input
            type="radio"
            name={group}
            value={option.value}
            checked={option.value === value}
            onChange={() => onChange(option.value)}
          />
          {option.label}
        </label>
      ))}
    </fieldset>
  )
}
