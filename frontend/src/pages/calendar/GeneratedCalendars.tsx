// Generated calendars: events a provider makes when they're shown (a school-day rotation, …), never stored and never
// editable. Making one (a provider and its JSON spec, starting from the provider's example) and the settings drawer's
// section for its spec. API: GET /calendar/kinds (providers), POST/PATCH /calendar/calendars {kind, generator}.
import { useState } from 'react'
import { Button, Dialog, Field, Input, PanelSection, Select, Textarea } from '../../components/ui'
import { toast } from '../../components/toast'
import { useMe } from '../../lib/queries'
import type { Calendar } from '../../lib/types'
import { useKinds } from './api'
import { useCreateCalendar, useSaveCalendar } from './calendarsApi'
import { ColourChoice } from './ColourChoice'
import { CAL_COLOURS } from './colours'
import type { CalendarDetail } from './types'

/** The spec as typed: an object, or what's wrong with it. */
function parseSpec(text: string): Record<string, unknown> | string {
  try {
    const v: unknown = JSON.parse(text)
    return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : 'The spec is a JSON object: { … }'
  } catch (e) {
    return `Not valid JSON: ${(e as Error).message}`
  }
}

const specClass = 'font-mono text-xs'

/** Mounted only while open. The provider's example spec fills the field until it's edited. */
export function NewGeneratedDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (c: Calendar) => void }) {
  const providers = useKinds().data?.providers ?? []
  const zone = useMe().data?.timezone ?? ''
  const [key, setKey] = useState('')
  const p = providers.find((x) => x.key === key) ?? providers[0]
  const [name, setName] = useState('')
  const [colour, setColour] = useState(CAL_COLOURS[9])
  const [text, setText] = useState<string | null>(null)
  const spec = text ?? (p ? JSON.stringify(p.example, null, 2) : '')
  const parsed = parseSpec(spec)
  const create = useCreateCalendar()
  const ok = !!p && typeof parsed !== 'string' && !create.isPending
  const submit = () =>
    ok &&
    create.mutate(
      {
        name: name.trim() || p.label,
        colour,
        icon: 'calendar',
        kind: 'generated',
        generator: { provider: p.key, spec: parsed },
        time_zone: zone,
      },
      {
        onSuccess: (c) => {
          onClose()
          onCreated(c)
        },
      },
    )
  return (
    <Dialog
      open
      onClose={onClose}
      title="New generated calendar"
      width="32rem"
      footer={
        <>
          <span className="flex-1" />
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!ok} onClick={submit}>
            Create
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
        <p className="text-xs text-muted">
          Its events are worked out when they're shown, from the rules below; none are stored and they can't be changed. It's listed under
          Generated, apart from your calendars.
        </p>
        <Field label="Type" hint={p?.description}>
          <Select
            value={p?.key ?? ''}
            onChange={(e) => {
              setKey(e.target.value)
              setText(null)
            }}
          >
            {providers.map((x) => (
              <option key={x.key} value={x.key}>
                {x.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder={p?.label} maxLength={64} autoFocus />
        </Field>
        <Field label="Rules (JSON)" error={typeof parsed === 'string' ? parsed : null}>
          <Textarea size="lg" rows={8} className={specClass} value={spec} onChange={(e) => setText(e.target.value)} spellCheck={false} />
        </Field>
        <div className="grid gap-1.25">
          <span className="text-xs font-medium text-muted">Colour</span>
          <ColourChoice value={colour} onChange={(c) => setColour(c || CAL_COLOURS[9])} />
        </div>
      </form>
    </Dialog>
  )
}

/** The settings drawer's section for a generated calendar: what makes it, and its rules (owners and admins edit
 *  them). Keyed by the saved spec, so a save starts the field again from it. */
export function GeneratorSection({ cal, manage }: { cal: CalendarDetail; manage: boolean }) {
  const g = cal.generator
  const about = useKinds().data?.providers.find((p) => p.key === g?.provider)?.description
  const save = useSaveCalendar(cal.id)
  const saved = JSON.stringify(g?.spec ?? {}, null, 2)
  const [text, setText] = useState(saved)
  const parsed = parseSpec(text)
  if (!g) return null
  return (
    <PanelSection id="cs-generator" title="Generated">
      <p className="text-xs text-muted">
        <strong className="font-medium text-fg">{g.label}.</strong> {about} Its events are made when they're shown, never stored, and can't
        be changed.{g.slow ? ' It takes a while to make them, so they load after your other events.' : ''}
      </p>
      <Field label="Rules (JSON)" error={typeof parsed === 'string' ? parsed : null}>
        <Textarea
          size="lg"
          rows={8}
          className={specClass}
          value={text}
          onChange={(e) => setText(e.target.value)}
          readOnly={!manage}
          spellCheck={false}
        />
      </Field>
      {manage && (
        <Button
          size="sm"
          className="justify-self-start"
          disabled={text === saved || typeof parsed === 'string' || save.isPending}
          onClick={() =>
            typeof parsed !== 'string' &&
            save.mutate({ generator: { provider: g.provider, spec: parsed } }, { onSuccess: () => toast.show('Rules saved') })
          }
        >
          Save rules
        </Button>
      )}
    </PanelSection>
  )
}
