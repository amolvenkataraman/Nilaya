// The event form's time fields, which change with the kind: start and end for an event, dates for an all-day
// one, a due time (and Done) for a deadline. Typed on the display zone's clock, with a note when that isn't yours.
import type { Dispatch, SetStateAction } from 'react'
import { Icon } from '../../components/Icon'
import { Field, FieldRow, Input, Switch } from '../../components/ui'
import { HOME_ZONE, type Zone } from '../../lib/zones'
import { type EventForm, movedEnd } from './eventForm'
import { fromZoneInput, gmtLabel, zoneCity } from './zone'

export function EventWhen({
  f,
  setF,
  tz,
  editing,
}: {
  f: EventForm
  setF: Dispatch<SetStateAction<EventForm>>
  tz: Zone
  /** An existing event: a deadline can be marked done. */
  editing: boolean
}) {
  const set = <K extends keyof EventForm>(k: K, v: EventForm[K]) => setF((x) => ({ ...x, [k]: v }))
  return (
    <>
      {tz && f.kind !== 'all_day' && (
        <p className="m-0 flex items-center gap-1.5 text-xs text-accent">
          <Icon name="globe" size={12} /> Times are in {zoneCity(tz)} (
          {gmtLabel(new Date(fromZoneInput(f.start, tz) ?? Date.now()).getTime(), tz)}), the zone shown in this window. Yours is{' '}
          {zoneCity(HOME_ZONE)}.
        </p>
      )}
      {f.kind === 'event' && (
        <FieldRow>
          <Field label="Starts">
            <Input
              type="datetime-local"
              value={f.start}
              onChange={(e) => {
                const v = e.target.value
                const end = movedEnd(f, v, tz)
                setF((x) => ({ ...x, start: v, ...(end ? { end } : {}) }))
              }}
              required
            />
          </Field>
          <Field label="Ends">
            <Input type="datetime-local" value={f.end} min={f.start} onChange={(e) => set('end', e.target.value)} required />
          </Field>
        </FieldRow>
      )}
      {f.kind === 'all_day' && (
        <FieldRow>
          <Field label="From">
            <Input
              type="date"
              value={f.startDate}
              onChange={(e) => {
                const v = e.target.value
                // The end date never falls before the start (YYYY-MM-DD strings compare in date order).
                setF((x) => ({ ...x, startDate: v, endDate: [x.endDate, v].sort()[1] }))
              }}
              required
            />
          </Field>
          <Field label="To">
            <Input type="date" value={f.endDate} min={f.startDate} onChange={(e) => set('endDate', e.target.value)} />
          </Field>
        </FieldRow>
      )}
      {f.kind === 'deadline' && (
        <FieldRow>
          <Field label="Due">
            <Input type="datetime-local" value={f.start} onChange={(e) => set('start', e.target.value)} required />
          </Field>
          {editing && (
            <div className="flex h-8 items-center self-end">
              <Switch checked={f.completed} onChange={(v) => set('completed', v)} label="Done" />
            </div>
          )}
        </FieldRow>
      )}
    </>
  )
}
