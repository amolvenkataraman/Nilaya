// New / edit habit: templates to start from, name, yes/no or measurable (goal, unit, target per period),
// schedule, icon, colour, reminder, dates and notes; Archive and Delete when editing. The form's values and body
// are in habitForm.ts, the pickers in HabitPickers. Each opening remounts the form, so it starts from the habit as
// it is now (or blank); closing with unsaved changes asks first.
import { useState } from 'react'
import { useNavigate } from 'react-router'
import {
  Button,
  ColourPicker,
  Confirm,
  Dialog,
  DialogCancel,
  Field,
  FieldGroup,
  FieldRow,
  Input,
  Segmented,
  Select,
  Switch,
  Textarea,
} from '../../components/ui'
import { useDayRule, userDayKey } from '../../lib/preferences'
import { useOpenCount } from '../../lib/useOpenCount'
import { useArchiveHabit, useDeleteHabit, useSaveHabit, type Goal, type Habit, type Period } from './api'
import { HABIT_COLOURS } from './HabitBadge'
import { blankHabit, fromHabit, fromTemplate, type HabitForm, habitBody, withPeriod } from './habitForm'
import { DayPicker, IconGrid, TemplateChips } from './HabitPickers'

const KINDS = [
  { value: 'yesno', label: 'Yes / no' },
  { value: 'measurable', label: 'Measurable' },
] as const
const SCHEDULES = [
  { value: 'daily', label: 'Every day' },
  { value: 'weekdays', label: 'Some days' },
  { value: 'interval', label: 'Every N days' },
] as const
/** The palette's default ('') is the accent, which the picker shows as a swatch of its own. */
const ACCENT = 'var(--app-accent)'
const SWATCHES = HABIT_COLOURS.map(([hex]) => hex || ACCENT)
const SWATCH_NAMES = Object.fromEntries(HABIT_COLOURS.map(([hex, name]) => [hex || ACCENT, name]))

interface Props {
  open: boolean
  habit: Habit | null
  onClose: () => void
  onSaved?: (h: Habit) => void
}

export function HabitDialog(props: Props) {
  return <HabitFormDialog key={useOpenCount(props.open)} {...props} />
}

function HabitFormDialog({ open, habit, onClose, onSaved }: Props) {
  const save = useSaveHabit()
  const archive = useArchiveHabit()
  const remove = useDeleteHabit()
  const navigate = useNavigate()
  const [confirmDelete, setConfirmDelete] = useState(false)
  const dayRule = useDayRule()
  const [initial] = useState<HabitForm>(() => (habit ? fromHabit(habit) : blankHabit(userDayKey(new Date(), dayRule))))
  const [f, setF] = useState(initial)
  const [error, setError] = useState('')
  const set = <K extends keyof HabitForm>(k: K, v: HabitForm[K]) => setF((x) => ({ ...x, [k]: v }))
  const dirty = !save.isPending && JSON.stringify(f) !== JSON.stringify(initial)

  const submit = () => {
    const body = habitBody(f)
    if (typeof body === 'string') return setError(body)
    save.mutate(
      { id: habit?.id, body },
      {
        onSuccess: (h) => {
          onSaved?.(h)
          onClose()
        },
        onError: (e) => setError((e as Error).message),
      },
    )
  }

  const showTarget = f.kind === 'measurable' || f.period !== 'day'
  return (
    <Dialog
      open={open}
      onClose={onClose}
      dirty={dirty && (habit ? `Your changes to "${habit.name}" haven't been saved.` : "This habit hasn't been saved.")}
      title={habit ? 'Edit habit' : 'New habit'}
      width="34rem"
      footer={
        <>
          {habit && (
            <>
              <Button
                variant="ghost"
                onClick={() => {
                  archive.mutate({ id: habit.id, archived: !habit.archived })
                  onClose()
                }}
              >
                {habit.archived ? 'Unarchive' : 'Archive'}
              </Button>
              <Button variant="ghost" onClick={() => setConfirmDelete(true)}>
                Delete
              </Button>
            </>
          )}
          {error && (
            <span className="min-w-0 flex-auto text-xs text-danger" role="alert">
              {error}
            </span>
          )}
          <span className="flex-1" />
          <DialogCancel />
          <Button variant="primary" onClick={submit} disabled={save.isPending}>
            {habit ? 'Save' : 'Create habit'}
          </Button>
        </>
      }
    >
      <form
        className="grid gap-3.5"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        {!habit && (
          <FieldGroup label="Start from">
            <TemplateChips
              name={f.name}
              onPick={(t) => {
                setF((x) => fromTemplate(x, t))
                setError('')
              }}
            />
          </FieldGroup>
        )}
        <Field label="Name">
          <Input value={f.name} onChange={(e) => set('name', e.target.value)} maxLength={80} placeholder="e.g. Read 20 minutes" autoFocus />
        </Field>

        <FieldGroup label="Type">
          <Segmented
            label="Type"
            value={f.kind}
            options={KINDS}
            onChange={(kind) => setF((x) => (kind === 'yesno' ? { ...x, kind, goal: 'at_least' } : { ...x, kind }))}
          />
        </FieldGroup>

        {f.kind === 'measurable' && (
          <FieldRow>
            <Field label="Goal">
              <Select value={f.goal} onChange={(e) => set('goal', e.target.value as Goal)}>
                <option value="at_least">At least</option>
                <option value="at_most">At most (a limit)</option>
              </Select>
            </Field>
            <Field label="Unit">
              <Input value={f.unit} onChange={(e) => set('unit', e.target.value)} maxLength={24} placeholder="glasses, minutes, km" />
            </Field>
          </FieldRow>
        )}

        <FieldRow>
          {showTarget && (
            <Field label={f.kind === 'yesno' ? 'Times' : 'Target'}>
              <Input
                type="number"
                inputMode="decimal"
                min={0}
                step={f.kind === 'yesno' ? 1 : 'any'}
                max={f.kind === 'yesno' ? (f.period === 'week' ? 7 : 31) : 1000000}
                value={f.target}
                onChange={(e) => set('target', e.target.value)}
              />
            </Field>
          )}
          <Field label="Per">
            <Select value={f.period} onChange={(e) => setF((x) => withPeriod(x, e.target.value as Period))}>
              <option value="day">Day</option>
              <option value="week">Week</option>
              <option value="month">Month</option>
            </Select>
          </Field>
        </FieldRow>
        {f.kind === 'measurable' && f.goal === 'at_most' && (
          <span className="-mt-2 text-xs text-muted">A limit: days are kept unless you log going over.</span>
        )}

        <FieldGroup
          label="Schedule"
          hint={f.period !== 'day' ? 'Shows on these days until the goal is met.' : 'Days off the schedule never break a streak.'}
        >
          <div className="flex flex-wrap items-center gap-2">
            <Segmented label="Schedule" value={f.schedule} options={SCHEDULES} onChange={(v) => set('schedule', v)} />
            {f.schedule === 'weekdays' && <DayPicker value={f.weekdays} onChange={(v) => set('weekdays', v)} label="Scheduled days" />}
            {f.schedule === 'interval' && (
              <label className="flex items-center gap-2 text-sm" htmlFor="h-interval">
                Every{' '}
                <Input
                  id="h-interval"
                  width="content"
                  className="w-18"
                  type="number"
                  min={1}
                  max={365}
                  value={f.interval}
                  onChange={(e) => set('interval', e.target.value)}
                  aria-label="Interval in days"
                />{' '}
                days from the start date
              </label>
            )}
          </div>
        </FieldGroup>

        <FieldGroup label="Icon">
          <IconGrid value={f.icon} name={f.name} onChange={(i) => set('icon', i)} />
        </FieldGroup>

        <FieldGroup label="Colour">
          <ColourPicker
            value={f.colour || ACCENT}
            colours={SWATCHES}
            names={SWATCH_NAMES}
            onChange={(c) => set('colour', !c || c === ACCENT ? '' : c)}
          />
        </FieldGroup>

        <FieldGroup label="Reminder" hint={f.reminder ? "Sent through your notification channels if the habit isn't done yet." : undefined}>
          <div className="flex flex-wrap items-center gap-2">
            <Switch checked={f.reminder} onChange={(v) => set('reminder', v)} label={f.reminder ? '' : 'Off'} />
            {f.reminder && (
              <>
                <Input
                  width="content"
                  className="w-28"
                  type="time"
                  value={f.reminder_time}
                  onChange={(e) => set('reminder_time', e.target.value)}
                  aria-label="Reminder time"
                />
                <DayPicker value={f.reminder_days} onChange={(v) => set('reminder_days', v)} label="Reminder days" />
              </>
            )}
          </div>
        </FieldGroup>

        <FieldRow>
          <Field label="Start">
            <Input type="date" value={f.start_date} onChange={(e) => set('start_date', e.target.value)} />
          </Field>
          <Field label="End (optional)">
            <Input type="date" value={f.end_date} onChange={(e) => set('end_date', e.target.value)} />
          </Field>
        </FieldRow>

        <Field label="Notes">
          <Textarea
            rows={2}
            value={f.description}
            onChange={(e) => set('description', e.target.value)}
            maxLength={2000}
            placeholder="Why this habit matters (optional)"
          />
        </Field>
      </form>
      {habit && (
        <Confirm
          open={confirmDelete}
          title={`Delete "${habit.name}"?`}
          body="All of its history is deleted too. Archive it instead to keep the stats."
          onConfirm={() => {
            remove.mutate(habit.id, { onSuccess: () => navigate('/habits') })
            onClose()
          }}
          onClose={() => setConfirmDelete(false)}
        />
      )}
    </Dialog>
  )
}
