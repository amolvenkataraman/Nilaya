// A task list's reminder settings in the project dialog: who its tasks remind, and how long before they're due
// (none = each person's own lead time from Notifications › Reminders). The server's limits: at most 5 lead
// times, each up to 4 weeks.
import { ReminderPicker } from '../../components/ReminderPicker'
import { Field, Select } from '../../components/ui'
import type { ProjectReminders } from '../../lib/types'

export const DEFAULT_REMINDERS: ProjectReminders = { remind: 'both', reminder_minutes: [] }
const PRESETS = [5, 15, 30, 60, 180, 720, 1440, 2880, 10080, 40320]
const WHO: { value: ProjectReminders['remind']; label: string }[] = [
  { value: 'both', label: 'Assignees and the creator' },
  { value: 'assignees', label: 'Assignees only' },
  { value: 'creator', label: 'The creator only' },
]

export function ProjectRemindersFields({
  value,
  onChange,
}: {
  /** Null while the list's settings load. */
  value: ProjectReminders | null
  onChange: (r: ProjectReminders) => void
}) {
  const r = value ?? DEFAULT_REMINDERS
  return (
    <>
      <Field label="Remind" hint="Only people who can still open the task. A task with no assignees reminds its creator.">
        <Select
          value={r.remind}
          disabled={!value}
          onChange={(e) => onChange({ ...r, remind: WHO.find((w) => w.value === e.target.value)?.value ?? r.remind })}
        >
          {WHO.map((w) => (
            <option key={w.value} value={w.value}>
              {w.label}
            </option>
          ))}
        </Select>
      </Field>
      <ReminderPicker
        label="Reminder times"
        value={r.reminder_minutes}
        presets={PRESETS}
        max={5}
        disabled={!value}
        empty="Each person's own"
        hint="Before a task is due, for tasks without reminders of their own. With none, each person's Notifications › Reminders setting applies."
        onChange={(m) => onChange({ ...r, reminder_minutes: m })}
      />
    </>
  )
}
