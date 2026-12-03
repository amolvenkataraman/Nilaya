// Reminder lead times as removable pills, with a select of presets to add one: an event's reminders, a task
// list's default ones. The list stays sorted and without repeats.
import { minutesText } from '../lib/format'
import { Icon } from './Icon'
import { chipClass, fieldClass, FieldGroup } from './ui'

const select = fieldClass.select({ size: 'sm', width: 'content' })
const pill = chipClass({ className: 'cursor-pointer hover:text-fg' })

export function ReminderPicker({
  label = 'Reminders',
  value,
  onChange,
  presets,
  empty,
  max,
  disabled,
  hint,
}: {
  label?: string
  value: number[]
  onChange: (minutes: number[]) => void
  /** Lead times in minutes the select offers. */
  presets: number[]
  /** The select's text while the list is empty (what having none means here). */
  empty: string
  /** The most reminders allowed: the select goes away at the limit. */
  max?: number
  disabled?: boolean
  hint?: string
}) {
  const full = max !== undefined && value.length >= max
  return (
    <FieldGroup label={label} hint={hint}>
      <div className="flex min-h-8 flex-wrap items-center gap-1">
        {value.map((m) => (
          <button
            type="button"
            key={m}
            className={pill}
            disabled={disabled}
            onClick={() => onChange(value.filter((x) => x !== m))}
            aria-label={`Remove ${minutesText(m)}`}
            title="Remove"
          >
            {minutesText(m)} {!disabled && <Icon name="x" size={10} />}
          </button>
        ))}
        {!full && !disabled && (
          <select
            className={select}
            value=""
            aria-label="Add a reminder"
            onChange={(e) => e.target.value && onChange([...value, Number(e.target.value)].sort((a, b) => a - b))}
          >
            <option value="">{value.length ? '+ Add' : empty}</option>
            {presets
              .filter((m) => !value.includes(m))
              .map((m) => (
                <option key={m} value={m}>
                  {minutesText(m)}
                </option>
              ))}
          </select>
        )}
        {disabled && !value.length && <span className="text-sm text-muted">{empty}</span>}
      </div>
    </FieldGroup>
  )
}
