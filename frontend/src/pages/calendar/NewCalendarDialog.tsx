// New calendar: your own (blank, or also importing events from a link: iCalendar, public Google, UWaterloo WCMS), or
// a subscription to an iCalendar link (a read-only copy of it), with a preview of the link first. Mounted only while
// open, so every opening starts from the defaults. Loaded on demand.
import { useState } from 'react'
import { Button, Dialog, Field, FieldRow, Input, PanelRow, Segmented, Switch } from '../../components/ui'
import type { Calendar } from '../../lib/types'
import { useCalendarIcons } from './api'
import { useCreateCalendar } from './calendarsApi'
import { ColourChoice } from './ColourChoice'
import { CAL_COLOURS } from './colours'
import { IconPicker } from './IconPicker'
import { clampMonths, MAX_SYNC_MONTHS, SourceFields, sourceProblem, type SourceType } from './SyncSetup'

type Kind = 'own' | 'subscribed'
const KINDS = [
  { value: 'own', label: 'Own calendar', icon: 'calendar' },
  { value: 'subscribed', label: 'Subscribe to a URL', icon: 'link' },
] as const
const ABOUT: Record<Kind, string> = {
  own: "Yours to fill. It can also import events from a link: those keep their source's times and text, and you choose their category, colour and reminders.",
  subscribed:
    "A read-only copy of an iCalendar (.ics) link, kept in step with it: events can't be added, changed or deleted here. Its name, colour and icon are yours.",
}

export default function NewCalendarDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (c: Calendar) => void }) {
  const icons = useCalendarIcons().data ?? []
  const [kind, setKind] = useState<Kind>('own')
  const [importing, setImporting] = useState(false)
  const [name, setName] = useState('')
  const [colour, setColour] = useState(CAL_COLOURS[0])
  const [icon, setIcon] = useState('calendar')
  const [type, setType] = useState<SourceType>(1)
  const [url, setUrl] = useState('')
  const [auto, setAuto] = useState(true)
  const [back, setBack] = useState(1)
  const [ahead, setAhead] = useState(6)
  const subscribing = kind === 'subscribed'
  const linked = subscribing || importing
  const source: SourceType = subscribing ? 1 : type
  const create = useCreateCalendar()
  const ok = !!name.trim() && (!linked || !sourceProblem(source, url))
  const submit = () =>
    ok &&
    create.mutate(
      {
        name: name.trim(),
        colour,
        icon,
        kind,
        sync: linked
          ? {
              calendar_type: source,
              calendar_url: url.trim(),
              auto_sync: auto,
              ...(subscribing ? {} : { sync_past_months: back, sync_future_months: ahead }),
            }
          : undefined,
      },
      {
        onSuccess: (c) => {
          onClose()
          onCreated(c)
        },
      },
    )
  const months = (label: string, value: number, set: (n: number) => void) => (
    <Field label={label}>
      <Input type="number" min={0} max={MAX_SYNC_MONTHS} value={value} onChange={(e) => set(clampMonths(e.target.value))} />
    </Field>
  )
  const sourceFields = (
    <SourceFields
      type={source}
      url={url}
      onType={subscribing ? undefined : setType}
      onUrl={setUrl}
      onFound={({ name: n, colour: c }) => {
        if (n) setName((cur) => (cur.trim() ? cur : n.slice(0, 64)))
        if (c) setColour((cur) => (cur === CAL_COLOURS[0] ? c : cur))
      }}
      autoFocus
    />
  )
  return (
    <Dialog
      open
      onClose={onClose}
      title="New calendar"
      width="32rem"
      footer={
        <>
          <span className="flex-1" />
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!ok || create.isPending} onClick={submit}>
            {subscribing ? 'Subscribe' : importing ? 'Create and import' : 'Create calendar'}
          </Button>
        </>
      }
    >
      <form
        className="grid gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <div className="grid gap-1.5">
          <Segmented
            label="Kind of calendar"
            className={`w-full flex-wrap [&>button]:flex-1 [&>button]:justify-center [&>button]:whitespace-nowrap`}
            value={kind}
            onChange={setKind}
            options={KINDS}
          />
          <p className="text-xs text-muted">{ABOUT[kind]}</p>
        </div>
        {subscribing && sourceFields}
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} autoFocus={!linked} />
        </Field>
        {!subscribing && (
          <PanelRow label="Import events from a link" help="An iCalendar link, a public Google calendar or UWaterloo WCMS.">
            <Switch checked={importing} onChange={setImporting} ariaLabel="Import events from a link" />
          </PanelRow>
        )}
        {importing && !subscribing && sourceFields}
        {linked && (
          <PanelRow label="Sync automatically" help="Keeps it up to date in the background.">
            <Switch checked={auto} onChange={setAuto} ariaLabel="Sync automatically" />
          </PanelRow>
        )}
        {importing && !subscribing && (
          <FieldRow>
            {months('Months back', back, setBack)}
            {months('Months ahead', ahead, setAhead)}
          </FieldRow>
        )}
        <div className="grid gap-1.25">
          <span className="text-xs font-medium text-muted">Colour</span>
          <ColourChoice value={colour} onChange={(c) => setColour(c || CAL_COLOURS[0])} />
        </div>
        <div className="grid gap-1.25">
          <span className="text-xs font-medium text-muted">Icon</span>
          <IconPicker value={icon} onChange={setIcon} icons={icons} />
        </div>
        <button type="submit" hidden />
      </form>
    </Dialog>
  )
}
