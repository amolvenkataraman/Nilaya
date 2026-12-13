// Create or edit an event (read-only for calendars you can't edit). Times are typed on the display zone's clock
// (EventWhen); the form's values and body live in eventForm.ts, reminders in the shared ReminderPicker, the "More" section in
// EventMore. Closing with unsaved changes asks first.
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Icon } from '../../components/Icon'
import {
  Button,
  buttonClass,
  Confirm,
  Dialog,
  DialogCancel,
  Field,
  FieldRow,
  Input,
  Menu,
  MenuItem,
  MenuLabel,
  MenuSeparator,
  Segmented,
  Select,
  Textarea,
} from '../../components/ui'
import { toast } from '../../components/toast'
import { useCalendars, useCategories } from '../../lib/queries'
import { writePref } from '../../lib/storage'
import type { Calendar } from '../../lib/types'
import type { AttendeeDraft } from './Attendees'
import {
  eventDetailQuery,
  useAttendeeMutations,
  useCreateEvent,
  useDeleteEvent,
  useDuplicateEvent,
  useOwnerCategories,
  useTaskFromEvent,
  useUpdateEvent,
  type Scope,
} from './api'
import { defaultCalendar, type EventDraft, formBody, initialForm, type Kind, LAST_CAL, REMINDER_PRESETS, REPEATS } from './eventForm'
import { EventMore } from './EventMore'
import { ReminderPicker } from '../../components/ReminderPicker'
import { EventWhen } from './EventWhen'
import { isUncategorized } from './format'
import { useCalPrefs } from './zone'
import { WITH } from './layers'

export type { EventDraft } from './eventForm'

const KINDS = [
  { value: 'event', label: 'Event', icon: 'clock' },
  { value: 'all_day', label: 'All day', icon: 'calendar' },
  { value: 'deadline', label: 'Deadline', icon: 'flag' },
] as const

export function EventDialog({ draft, onClose }: { draft: EventDraft; onClose: () => void }) {
  const cals = useCalendars().data ?? []
  const ownCats = useCategories().data
  const editing = 'event' in draft ? draft.event : null
  const { tz } = useCalPrefs()
  const [initial] = useState(() => initialForm(draft, tz))
  const [f, setF] = useState(initial)
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [more, setMore] = useState(
    () =>
      !!(
        editing &&
        (editing.colour ||
          editing.icon ||
          editing.tags?.length ||
          editing.place ||
          editing.meeting_url ||
          editing.status === 'tentative' ||
          editing.visibility === 'private')
      ),
  )
  const recurring = !!(editing && (editing.recurring || editing.series_id))
  const [scope, setScope] = useState<Scope>('this')
  // Reminders and attendees live on the event detail; load them (cached) when editing.
  const detail = useQuery({ ...eventDetailQuery(editing?.id ?? ''), enabled: !!editing })
  const reminders = f.reminders ?? detail.data?.reminders ?? null
  const [pending, setPending] = useState<AttendeeDraft[]>([])
  const create = useCreateEvent()
  const update = useUpdateEvent()
  const remove = useDeleteEvent()
  const dup = useDuplicateEvent()
  const toTask = useTaskFromEvent()
  const attendees = useAttendeeMutations()
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((x) => ({ ...x, [k]: v }))

  const editable = useMemo(() => cals.filter((c) => c.can_edit && c.active), [cals])
  const calendarId = f.calendar ?? defaultCalendar(cals)
  const cal = cals.find((c) => c.id === calendarId)
  const readOnly = !!editing && !cals.find((c) => c.id === editing.calendar_id)?.can_edit
  // Categories belong to the calendar's owner: someone else's calendar uses theirs.
  const foreign = cal && cal.role !== 'owner' ? cal.id : null
  const ownerCats = useOwnerCategories(foreign).data
  const cats = (foreign != null ? ownerCats : ownCats) ?? []
  const busy = create.isPending || update.isPending
  const dirty = !readOnly && !busy && (pending.length > 0 || JSON.stringify(f) !== JSON.stringify(initial))

  function save() {
    setError('')
    const b = formBody(f, calendarId, tz)
    if (typeof b === 'string') return setError(b)
    writePref(LAST_CAL, b.calendar_id)
    if (editing) {
      update.mutate(
        {
          id: editing.id,
          scope: recurring ? scope : undefined,
          body: { ...b, completed: f.kind === 'deadline' ? f.completed : undefined },
        },
        {
          onSuccess: () => {
            toast.show('Event saved')
            onClose()
          },
        },
      )
    } else {
      create.mutate(b, {
        onSuccess: (e) => {
          // Attendees have their own endpoint: add the queued ones once the event exists.
          for (const a of pending) attendees.add.mutate({ eventId: e.id, attendee: a })
          toast.show(`Created "${e.name}"`)
          onClose()
        },
      })
    }
  }

  const title = readOnly ? 'Event' : editing ? 'Edit event' : 'New event'
  return (
    <>
      <Dialog
        open
        onClose={onClose}
        dirty={dirty && (editing ? `Your changes to "${editing.name}" haven't been saved.` : "This event hasn't been saved.")}
        title={title}
        width="34rem"
        footer={
          <>
            {editing && !readOnly && (
              <>
                <Button variant="danger" icon aria-label="Delete event" title="Delete" onClick={() => setConfirm(true)}>
                  <Icon name="trash" />
                </Button>
                <MoreActions
                  onDuplicate={(days) => dup.mutate({ id: editing.id, days }, { onSuccess: onClose })}
                  onTask={WITH.tasks ? () => toTask.mutate(editing.id) : undefined}
                />
              </>
            )}
            {readOnly && editing && WITH.tasks && (
              <Button onClick={() => toTask.mutate(editing.id)}>
                <Icon name="tasks" /> Make a task
              </Button>
            )}
            <span className="flex-1" />
            <DialogCancel>{readOnly ? 'Close' : 'Cancel'}</DialogCancel>
            {!readOnly && (
              <Button variant="primary" onClick={save} disabled={busy}>
                {busy ? 'Saving…' : editing ? 'Save' : 'Create'}
              </Button>
            )}
          </>
        }
      >
        <form
          className="contents"
          onSubmit={(e) => {
            e.preventDefault()
            if (!readOnly) save()
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.metaKey || e.ctrlKey) && !readOnly) {
              e.preventDefault()
              save()
            }
          }}
        >
          <fieldset
            disabled={readOnly}
            className="m-0 grid min-w-0 gap-3 border-0 p-0 [&:disabled_:is(input,select,textarea)]:bg-bg [&:disabled_:is(input,select,textarea)]:opacity-100"
          >
            <Input
              size="lg"
              value={f.name}
              onChange={(e) => set('name', e.target.value)}
              placeholder="Add title"
              aria-label="Title"
              maxLength={256}
              autoFocus
            />
            <Segmented<Kind>
              className={`justify-self-start`}
              label="Type"
              value={f.kind}
              onChange={(k) => set('kind', k)}
              options={KINDS}
            />

            <EventWhen f={f} setF={setF} tz={tz} editing={!!editing} />

            <FieldRow>
              <Field label="Calendar">
                <span className="flex items-center gap-2">
                  <span className="size-2.5 flex-none rounded-full" style={{ background: f.colour || cal?.colour }} />
                  <Select value={calendarId ?? ''} onChange={(e) => set('calendar', Number(e.target.value))}>
                    {(readOnly && cal ? [cal] : editable).map((c: Calendar) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </Select>
                </span>
              </Field>
              <Field label="Category">
                <Select value={f.category} onChange={(e) => set('category', e.target.value === '' ? '' : Number(e.target.value))}>
                  <option value="">None</option>
                  {cats
                    .filter((c) => !isUncategorized(c))
                    .map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.label}
                      </option>
                    ))}
                </Select>
              </Field>
            </FieldRow>
            <FieldRow>
              <Field label="Repeat">
                <Select value={f.repeat} onChange={(e) => set('repeat', e.target.value)} disabled={recurring && scope === 'this'}>
                  {REPEATS.map(([r, l]) => (
                    <option key={r} value={r}>
                      {l}
                    </option>
                  ))}
                  <option value="custom">
                    {f.repeat === 'custom' && editing?.recurrence_text ? editing.recurrence_text : 'Custom (RRULE)…'}
                  </option>
                </Select>
                {f.repeat === 'custom' && (
                  <Input
                    value={f.rrule}
                    onChange={(e) => set('rrule', e.target.value)}
                    placeholder="FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH"
                    aria-label="Custom repeat rule (RRULE)"
                    maxLength={500}
                  />
                )}
              </Field>
              <ReminderPicker
                value={reminders ?? []}
                presets={REMINDER_PRESETS}
                // null: a new event the user hasn't touched, which gets the calendar's default reminders.
                empty={reminders === null && !editing ? 'Default' : 'None · add'}
                onChange={(r) => set('reminders', r)}
              />
            </FieldRow>
            <Field label="Location">
              <Input value={f.location} onChange={(e) => set('location', e.target.value)} placeholder="Add a place" maxLength={256} />
            </Field>
            <Field label="Description">
              <Textarea
                rows={3}
                value={f.description}
                onChange={(e) => set('description', e.target.value)}
                placeholder="Notes, links, agenda"
              />
            </Field>
            <Button variant="ghost" size="sm" className="justify-self-start" aria-expanded={more} onClick={() => setMore((m) => !m)}>
              <Icon name={more ? 'chevronDown' : 'chevronRight'} size={14} />
              More: colour, icon, tags, {WITH.places && 'place, '}meeting link, people, status
            </Button>
            {more && (
              <EventMore
                f={f}
                set={set}
                cal={cal}
                editing={editing}
                attendees={detail.data?.attendees ?? []}
                pending={pending}
                onPending={setPending}
              />
            )}
            {recurring && !readOnly && (
              <Field label="Apply changes to">
                <Select value={scope} onChange={(e) => setScope(e.target.value as Scope)}>
                  <option value="this">This event</option>
                  <option value="following">This and following events</option>
                  <option value="all">All events in the series</option>
                </Select>
              </Field>
            )}
            {readOnly && (
              <p className="text-xs text-muted">
                <Icon name="info" size={12} /> This calendar is read-only for you.
              </p>
            )}
            {error && (
              <p className="text-xs text-danger" role="alert">
                {error}
              </p>
            )}
            <button type="submit" hidden />
          </fieldset>
        </form>
      </Dialog>
      <Confirm
        open={confirm}
        title="Delete this event?"
        body={
          editing
            ? `"${editing.name}" will be removed from ${cals.find((c) => c.id === editing.calendar_id)?.name ?? 'its calendar'}.`
            : undefined
        }
        onClose={() => setConfirm(false)}
        onConfirm={() => {
          if (!editing) return
          remove.mutate({ id: editing.id, scope: recurring ? scope : undefined, done: 'Event deleted' })
          onClose()
        }}
      />
    </>
  )
}

/** Duplicate / make-a-task actions (no task without Tasks). */
function MoreActions({ onDuplicate, onTask }: { onDuplicate: (days: number) => void; onTask?: () => void }) {
  return (
    <Menu
      side="top"
      label="More actions"
      trigger={(p) => (
        <button {...p} type="button" className={buttonClass({ icon: true })} aria-label="More actions" title="More">
          <Icon name="more" />
        </button>
      )}
    >
      {() => (
        <>
          <MenuLabel>Duplicate</MenuLabel>
          <MenuItem icon="copy" onClick={() => onDuplicate(0)}>
            Same time
          </MenuItem>
          <MenuItem icon="copy" onClick={() => onDuplicate(1)}>
            Next day
          </MenuItem>
          <MenuItem icon="copy" onClick={() => onDuplicate(7)}>
            Next week
          </MenuItem>
          {onTask && (
            <>
              <MenuSeparator />
              <MenuItem icon="tasks" onClick={onTask}>
                Make a task
              </MenuItem>
            </>
          )}
        </>
      )}
    </Menu>
  )
}
