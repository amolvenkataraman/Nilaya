// The event form's reminders: one removable pill per reminder and a select to add a preset. `null` means the
// calendar's default reminders (a new event the user hasn't touched).
import { Icon } from '../../components/Icon'
import { FieldGroup } from '../../components/ui'
import { cn } from '../../lib/cn'
import { smallSelect } from './Attendees'
import { pill } from './chips'
import { REMINDER_PRESETS } from './eventForm'
import { minutesText } from './format'

export function EventReminders({
  reminders,
  isNew,
  onChange,
}: {
  reminders: number[] | null
  isNew: boolean
  onChange: (r: number[]) => void
}) {
  const list = reminders ?? []
  return (
    <FieldGroup label="Reminders">
      <div className="flex min-h-8 flex-wrap items-center gap-1">
        {list.map((m) => (
          <button
            type="button"
            key={m}
            className={cn(pill, 'cursor-pointer hover:text-fg')}
            onClick={() => onChange(list.filter((x) => x !== m))}
            title="Remove"
          >
            {minutesText(m)} <Icon name="x" size={10} />
          </button>
        ))}
        <select
          className={smallSelect}
          value=""
          aria-label="Add a reminder"
          onChange={(e) => e.target.value && onChange([...list, Number(e.target.value)].sort((a, b) => a - b))}
        >
          <option value="">{list.length ? '+ Add' : reminders === null && isNew ? 'Default' : 'None · add'}</option>
          {REMINDER_PRESETS.filter((m) => !list.includes(m)).map((m) => (
            <option key={m} value={m}>
              {minutesText(m)}
            </option>
          ))}
        </select>
      </div>
    </FieldGroup>
  )
}
