// Notifications › Reminders: the automatic reminders (events, deadlines, tasks, the morning agenda) and the nudges
// apps send (habits, birthdays), each app's rows from its definition (`reminders`), bound to fields of its own
// settings (GET/PATCH <app>/settings). Every change saves at once and says "Saved". Each row shows only while its
// integration is on, and the page hides a section with nothing in it. Rows come by kind (lead times first, then times,
// choices and switches), then in menu order.
import { useEffect, useState } from 'react'
import { useQueries } from '@tanstack/react-query'
import {
  cardClass,
  ErrorBox,
  Input,
  SavedMark,
  SaveStatus,
  Select,
  settingControl,
  SettingRow,
  SettingsSection,
  SkeletonRows,
  Switch,
} from '../../components/ui'
import type { ReminderRow } from '../../sdk/app'
import { REMINDERS } from '../registry'
import { appSettingsQuery, useSaveAppSettings } from './api'

const KINDS: ReminderRow['kind'][] = ['minutes', 'time', 'select', 'switch']
type Settings = Record<string, unknown>

/** The automatic reminders' apps and the nudging ones; the Reminders tab is there while either has rows. */
const AUTO = REMINDERS.filter((r) => r.section === 'auto')
const NUDGES = REMINDERS.filter((r) => r.section === 'app')
export const HAS_AUTO = AUTO.length > 0
export const HAS_APP = NUDGES.length > 0

/** "calendar and tasks", "Habits and Contacts". */
const both = (names: string[]) => names.join(' and ')

function minutesLabel(m: number): string {
  if (m === 0) return 'Off'
  if (m % 10080 === 0) return m === 10080 ? '1 week before' : `${m / 10080} weeks before`
  if (m % 1440 === 0) return m === 1440 ? '1 day before' : `${m / 1440} days before`
  if (m % 60 === 0) return m === 60 ? '1 hour before' : `${m / 60} hours before`
  return `${m} minutes before`
}

/** True for 2.5 s after `flash()`: the "Saved" mark. */
function useFlash(): [boolean, () => void] {
  const [on, setOn] = useState(0)
  useEffect(() => {
    if (!on) return
    const t = setTimeout(() => setOn(0), 2500)
    return () => clearTimeout(t)
  }, [on])
  return [on > 0, () => setOn((n) => n + 1)]
}

type Status = 'idle' | 'saving' | 'saved' | 'error'

/** Each app's settings (its query) and a save bound to them, with its rows. */
function useApps(apps: typeof REMINDERS, onStatus: (s: Exclude<Status, 'idle'>) => void) {
  const queries = useQueries({ queries: apps.map((a) => appSettingsQuery<Settings>(a.settings)) })
  const save = useSaveAppSettings<Settings>(onStatus)
  return {
    save,
    apps: apps.map((a, i) => ({ app: a, q: queries[i], save: (body: Settings) => save.mutate({ path: a.settings, body }) })),
  }
}

/** Every visible row of the given apps, by kind, then in app order, with its app's data and save. */
function sortedRows(apps: ReturnType<typeof useApps>['apps']) {
  return KINDS.flatMap((kind) => apps.flatMap((a) => a.app.rows.filter((r) => r.kind === kind).map((row) => ({ row, ...a }))))
}

export function RemindersTab() {
  // Each app keeps its own (the calendar's: events, deadlines, agenda, deadlines → tasks; Tasks': its lead time).
  const [status, setStatus] = useState<Status>('idle')
  const { apps, save } = useApps(AUTO, setStatus)
  useEffect(() => {
    if (status !== 'saved') return
    const t = setTimeout(() => setStatus('idle'), 2500)
    return () => clearTimeout(t)
  }, [status])
  const ready = apps.every((a) => a.q.data)
  const error = apps.find((a) => a.q.error)?.q.error

  return (
    <SettingsSection
      page
      title="Automatic reminders"
      description={`Notifications sent for your ${both(AUTO.map((a) => a.name.toLowerCase()))}, through the bell and your delivery channels.`}
      actions={
        <SaveStatus tone={status === 'saved' ? 'ok' : status === 'error' ? 'err' : undefined}>
          {status === 'saving' && 'Saving…'}
          {status === 'saved' && <SavedMark />}
          {status === 'error' && (save.error as Error | null)?.message}
        </SaveStatus>
      }
    >
      <div className={cardClass}>
        {ready ? (
          sortedRows(apps).map(({ row, app, q, save }) => <Row key={`${app.app}.${row.field}`} row={row} data={q.data!} save={save} />)
        ) : error ? (
          <ErrorBox
            error={error}
            retry={() => {
              for (const a of apps) if (a.q.error) a.q.refetch()
            }}
          />
        ) : (
          <SkeletonRows rows={5} />
        )}
      </div>
    </SettingsSection>
  )
}

export function AppReminders() {
  const [saved, flash] = useFlash()
  // Each app's rows as soon as its settings arrive.
  const { apps, save } = useApps(NUDGES, (s) => s === 'saved' && flash())
  if (!HAS_APP || apps.every((a) => a.q.isError)) return null
  const error = save.error as Error | null
  const names = NUDGES.map((a) => a.name)
  return (
    <SettingsSection
      page
      title={both([names[0], ...names.slice(1).map((n) => n.toLowerCase())])}
      description={`Nudges from the ${both(names)} app${names.length > 1 ? 's' : ''}.`}
      actions={<SaveStatus tone={saved ? 'ok' : undefined}>{saved && <SavedMark />}</SaveStatus>}
    >
      <div className={cardClass}>
        {sortedRows(apps).map(
          ({ row, app, q, save }) => q.data && <Row key={`${app.app}.${row.field}`} row={row} data={q.data} save={save} />,
        )}
        {apps.some((a) => a.q.isPending) && <SkeletonRows rows={2} />}
        {error && <p className="px-4 py-2 text-xs text-danger">{error.message}</p>}
      </div>
    </SettingsSection>
  )
}

/** One reminder row, bound to its field (and switch) in the app's settings. */
function Row({ row, data, save }: { row: ReminderRow; data: Settings; save: (body: Settings) => void }) {
  switch (row.kind) {
    case 'minutes':
      return (
        <MinutesRow
          id={row.id}
          label={row.label}
          hint={row.hint}
          value={data[row.field] as number}
          presets={row.presets}
          onChange={(v) => save({ [row.field]: v })}
        />
      )
    case 'time': {
      const on = data[row.toggle] as boolean
      return (
        <SettingRow label={row.label} hint={row.hint}>
          <Input
            type="time"
            {...settingControl}
            aria-label={row.timeLabel}
            value={(data[row.field] as string).slice(0, 5)}
            disabled={!on}
            onChange={(e) => e.target.value && save({ [row.field]: `${e.target.value}:00` })}
          />
          <Switch checked={on} onChange={(v) => save({ [row.toggle]: v })} ariaLabel={row.toggleLabel} />
        </SettingRow>
      )
    }
    case 'select':
      return (
        <SettingRow label={row.label} hint={row.hint} htmlFor={row.id}>
          <Select id={row.id} {...settingControl} value={data[row.field] as string} onChange={(e) => save({ [row.field]: e.target.value })}>
            {row.options.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </SettingRow>
      )
    case 'switch':
      return (
        <SettingRow label={row.label} hint={row.hint} inline>
          <Switch checked={data[row.field] as boolean} onChange={(v) => save({ [row.field]: v })} ariaLabel={row.toggleLabel} />
        </SettingRow>
      )
  }
}

function MinutesRow({
  id,
  label,
  hint,
  value,
  presets,
  onChange,
}: {
  id?: string
  label: string
  hint: string
  value: number
  presets: number[]
  onChange: (v: number) => void
}) {
  const options = presets.includes(value) ? presets : [...presets, value].sort((a, b) => a - b)
  return (
    <SettingRow label={label} hint={hint} htmlFor={id}>
      <Select id={id} {...settingControl} value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {options.map((m) => (
          <option key={m} value={m}>
            {minutesLabel(m)}
          </option>
        ))}
      </Select>
    </SettingRow>
  )
}
