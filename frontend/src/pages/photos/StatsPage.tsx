// Photos › Stats (/photos/stats): everything the classic Stats page shows, plus extras, on the chart kit. Photos and
// videos keep one colour each everywhere (slots 1 and 2): "All media" stacks them, the other switches show one.
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Icon } from '../../components/Icon'
import { BarList, ChartCard, Columns, type Series, series as slot } from '../../components/charts'
import { InlineFail } from '../../components/resilience'
import { pageClass, PageHead, QueryView, SkeletonRows } from '../../components/ui'
import { cn } from '../../lib/cn'
import { fmtDate, fmtHour, weekdayName } from '../../lib/dates'
import { StatTile, Unit, cardGridClass, smallSelectClass, tilesClass } from './StatCards'
import { type MonthCount, type Series as MediaSeries, monthKey, n, pct, statsOf, statsQuery } from './statsData'
import { fmtHms } from './util'
import { placeText } from '../../lib/format'

/** Change vs the previous period of the same length, as the classic page shows it (+100% from nothing). */
function Delta({ cur, prev }: { cur: number; prev: number }) {
  if (!prev && !cur) return <span className="text-xs text-muted">No items in either period</span>
  const p = prev ? ((cur - prev) / prev) * 100 : 100
  return (
    <span
      className={cn(
        'inline text-xs font-medium [&>svg]:mr-0.5 [&>svg]:inline [&>svg]:align-[-1px]',
        p > 0 ? 'text-success' : p < 0 ? 'text-danger' : 'text-muted',
      )}
      title={`Previous period: ${n(prev)} items`}
    >
      {p !== 0 && <Icon name={p > 0 ? 'arrowUp' : 'arrowDown'} size={12} />}
      {p > 0 ? '+' : ''}
      {p.toFixed(1)}% vs prior period ({n(prev)})
    </span>
  )
}

type Kind = 'all' | 'photo' | 'video' | 'duration'
const KINDS: [Kind, string][] = [
  ['all', 'All media'],
  ['photo', 'Photos only'],
  ['video', 'Videos only'],
  ['duration', 'Video duration'],
]
type Counts = { photos: number; videos: number; length_s: number }
const pick = (s: Counts, k: Kind) => (k === 'all' ? s.photos + s.videos : k === 'photo' ? s.photos : k === 'video' ? s.videos : s.length_s)
const fmtKind = (k: Kind) => (v: number) =>
  k === 'duration' ? fmtHms(v) : `${n(v)} ${k === 'photo' ? 'photos' : k === 'video' ? 'videos' : 'items'}`
const PHOTOS = slot(0)
const VIDEOS = slot(1)
const LEGEND = [
  { label: 'Photos', color: PHOTOS },
  { label: 'Videos', color: VIDEOS },
]

/** The chart's series for a media switch: photos and videos stacked, or the one asked for in its own colour. */
function kindSeries(rows: Counts[], k: Kind): Series[] {
  const of = (key: keyof Counts) => rows.map((r) => r[key])
  if (k === 'all')
    return [
      { name: 'Photos', values: of('photos'), color: PHOTOS },
      { name: 'Videos', values: of('videos'), color: VIDEOS },
    ]
  if (k === 'photo') return [{ name: 'Photos', values: of('photos'), color: PHOTOS }]
  return [{ name: k === 'video' ? 'Videos' : 'Video duration', values: of(k === 'video' ? 'videos' : 'length_s'), color: VIDEOS }]
}
/** What the readout adds to the chosen series: the rest of the column's breakdown. */
const tipExtra = (s: Counts, k: Kind) =>
  [
    k === 'video' ? `${n(s.photos)} photos` : '',
    k === 'photo' || k === 'duration' ? `${n(s.videos)} videos` : '',
    k !== 'duration' && s.length_s ? `${fmtHms(s.length_s)} of video` : '',
  ]
    .filter(Boolean)
    .map((value) => ({ value }))
const fmtValue = (k: Kind) => (v: number) => (k === 'duration' ? fmtHms(v) : n(v))

function KindSelect({ value, onChange, label }: { value: Kind; onChange: (k: Kind) => void; label: string }) {
  return (
    <select
      className={smallSelectClass}
      value={value}
      onChange={(e) => onChange(e.target.value as Kind)}
      aria-label={`${label}: media type`}
    >
      {KINDS.map(([k, l]) => (
        <option key={k} value={k}>
          {l}
        </option>
      ))}
    </select>
  )
}

/** A Series card (hour / day of month / month of year / weekday) with its own media switch. */
function ActivityCard({
  title,
  series,
  labels,
  tipLabels,
  labelSteps,
  note,
}: {
  title: string
  series: MediaSeries
  labels: string[]
  tipLabels: string[]
  labelSteps?: number[]
  note: (peak: string) => string
}) {
  const [kind, setKind] = useState<Kind>('all')
  const rows = labels.map((_, i) => ({ photos: series.photos[i] ?? 0, videos: series.videos[i] ?? 0, length_s: series.length_s[i] ?? 0 }))
  const values = rows.map((r) => pick(r, kind))
  const peak = values.some((v) => v > 0) ? values.indexOf(Math.max(...values)) : -1
  return (
    <ChartCard
      title={title}
      actions={<KindSelect value={kind} onChange={setKind} label={title} />}
      legend={kind === 'all' ? LEGEND : undefined}
      note={peak >= 0 ? note(tipLabels[peak]) : undefined}
    >
      <Columns
        title={title}
        labels={labels}
        series={kindSeries(rows, kind)}
        format={fmtValue(kind)}
        tipTitle={(i) => tipLabels[i]}
        tipRows={(i) => tipExtra(rows[i], kind)}
        labelSteps={labelSteps}
        height={170}
      />
    </ChartCard>
  )
}

type Range = '12m' | '24m' | '5y' | '10y' | 'all'
const RANGES: [Range, string][] = [
  ['12m', 'Past 12 months'],
  ['24m', 'Past 24 months'],
  ['5y', 'Past 5 years (monthly)'],
  ['10y', 'Past 10 years (yearly)'],
  ['all', 'All years (yearly)'],
]

/** Upload history columns: the last 12/24/60 months up to this month, or years (last 10, or every year). */
function historyRows(byMonth: MonthCount[], range: Range, now = new Date()) {
  const zero = { photos: 0, videos: 0, length_s: 0 }
  if (range === '10y' || range === 'all') {
    const years = new Map<number, typeof zero>()
    for (const m of byMonth) {
      const y = Number(m.month.slice(0, 4))
      const t = years.get(y) ?? { ...zero }
      t.photos += m.photos
      t.videos += m.videos
      t.length_s += m.length_s
      years.set(y, t)
    }
    const thisYear = now.getFullYear()
    const ys = [...years.keys()]
    const first = range === '10y' ? thisYear - 9 : Math.min(thisYear, ...ys)
    const last = range === '10y' ? thisYear : Math.max(first, ...ys)
    return Array.from({ length: last - first + 1 }, (_, i) => ({
      label: String(first + i),
      full: String(first + i),
      ...(years.get(first + i) ?? zero),
    }))
  }
  const count = { '12m': 12, '24m': 24, '5y': 60 }[range]
  const byKey = new Map(byMonth.map((m) => [m.month, m]))
  return Array.from({ length: count }, (_, i) => {
    const d = new Date(now.getFullYear(), now.getMonth() - (count - 1 - i), 15)
    const m = byKey.get(monthKey(d.getFullYear(), d.getMonth() + 1))
    return {
      label: fmtDate(d, count === 12 ? { month: 'short' } : { month: 'short', year: '2-digit' }),
      full: fmtDate(d, { month: 'short', year: 'numeric' }),
      ...(m ? { photos: m.photos, videos: m.videos, length_s: m.length_s } : zero),
    }
  })
}

function UploadHistory({ byMonth }: { byMonth: MonthCount[] }) {
  const [kind, setKind] = useState<Kind>('all')
  const [range, setRange] = useState<Range>('12m')
  const rows = useMemo(() => historyRows(byMonth, range), [byMonth, range])
  const values = rows.map((r) => pick(r, kind))
  const total = values.reduce((a, b) => a + b, 0)
  const peak = total > 0 ? values.indexOf(Math.max(...values)) : -1
  return (
    <ChartCard
      title="Upload history"
      className="col-span-full"
      legend={kind === 'all' ? LEGEND : undefined}
      actions={
        <>
          <KindSelect value={kind} onChange={setKind} label="Upload history" />
          <select
            className={smallSelectClass}
            value={range}
            onChange={(e) => setRange(e.target.value as Range)}
            aria-label="Upload history: range"
          >
            {RANGES.map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
        </>
      }
      note={
        total > 0 && (
          <>
            {RANGES.find(([k]) => k === range)?.[1]}: {fmtKind(kind)(total)} · busiest {rows[peak].full} ({fmtKind(kind)(values[peak])})
          </>
        )
      }
    >
      <Columns
        title="Upload history"
        labels={rows.map((r) => r.label)}
        series={kindSeries(rows, kind)}
        format={fmtValue(kind)}
        tipTitle={(i) => rows[i].full}
        tipRows={(i) => tipExtra(rows[i], kind)}
        labelFrom="end"
        height={220}
        empty="Nothing in this range."
      />
    </ChartCard>
  )
}

const DAYS = Array.from({ length: 31 }, (_, i) => String(i + 1))
const DAY_TIPS = Array.from({ length: 31 }, (_, i) => `Day ${i + 1} of the month`)
const range = (k: number, fn: (i: number) => string) => Array.from({ length: k }, (_, i) => fn(i))
const hour = (h: number) => fmtHour(new Date(2000, 0, 1, h))
const month = (i: number, style: 'short' | 'long') => fmtDate(new Date(2026, i, 15), { month: style })
// Monday first, as the server sends them.
const weekday = (i: number, style: 'short' | 'long') => weekdayName(new Date(2026, 10, 2 + i), style)
/** The activity charts' axis labels and tips in the account's formats: per mount, not module constants, as a
 *  format change remounts the page. Hour ticks every 3 hours: "3p", or "15" on a 24-hour clock. */
const activityLabels = () => ({
  hours: range(24, (h) => hour(h).replace(/:00$/, '').replace(/\s/g, '').toLowerCase().replace(/m$/, '')),
  hourTips: range(24, (h) => `${hour(h)}–${hour((h + 1) % 24)}`),
  months: range(12, (i) => month(i, 'short')),
  monthTips: range(12, (i) => month(i, 'long')),
  weekdays: range(7, (i) => weekday(i, 'short')),
  weekdayTips: range(7, (i) => weekday(i, 'long')),
})
const PERIODS = { week: 'Past 7 days', month: 'Past 30 days', ytd: 'Year to date', year: 'Past 365 days' } as const

export function StatsPage() {
  const q = useQuery(statsQuery)
  const s = useMemo(() => (q.data ? statsOf(q.data) : null), [q.data])
  const t = s?.totals
  const span =
    t?.first && t.last
      ? `${fmtDate(new Date(t.first), { month: 'short', year: 'numeric' })} – ${fmtDate(new Date(t.last), { month: 'short', year: 'numeric' })}`
      : ''
  return (
    <div className={pageClass(true)}>
      <PageHead
        title="Stats"
        sub={s ? (span ? `Totals and capture activity · ${span}` : 'Totals and capture activity for your libraries.') : undefined}
        className="mb-4"
      />
      <QueryView query={q} skeleton={<SkeletonRows rows={8} />}>
        {() => s && <StatsBody s={s} failed={q.isError} retry={() => q.refetch()} />}
      </QueryView>
    </div>
  )
}

function StatsBody({ s, failed, retry }: { s: ReturnType<typeof statsOf>; failed: boolean; retry: () => void }) {
  const t = s.totals
  const labels = useMemo(activityLabels, [])
  return (
    <>
      {failed && <InlineFail what="the latest stats (showing saved ones)" retry={retry} />}
      <div className={tilesClass}>
        <StatTile label="Total items" value={n(t.total)} sub="Combined media files" />
        <StatTile label="Photos" value={n(t.photos)} sub={`${pct(t.photos, t.total)} of library`} />
        <StatTile
          label="Videos"
          value={n(t.videos)}
          sub={
            <>
              {pct(t.videos, t.total)} of library{t.video_length_s ? ` · ${fmtHms(t.video_length_s)}` : ''}
            </>
          }
        />
        <StatTile
          label="Average quality"
          value={
            t.avg_megapixels ? (
              <>
                {t.avg_megapixels.toFixed(1)} <Unit>MP</Unit>
              </>
            ) : (
              '—'
            )
          }
          sub="For captured images"
        />
      </div>
      <h2 className="mt-1 mb-2 flex items-baseline gap-2 text-sm font-semibold">
        Recent activity <span className="text-xs text-muted">vs. prior period</span>
      </h2>
      <div className={tilesClass}>
        {(['week', 'month', 'ytd', 'year'] as const).map((k) => (
          <StatTile
            key={k}
            label={PERIODS[k]}
            value={
              <>
                {n(s.periods[k].count)} <Unit>items</Unit>
              </>
            }
            sub={<Delta cur={s.periods[k].count} prev={s.periods[k].previous} />}
          />
        ))}
      </div>
      <div className={cardGridClass}>
        <UploadHistory byMonth={s.by_month} />
        <ActivityCard
          title="Hourly activity"
          series={s.by_hour}
          labels={labels.hours}
          tipLabels={labels.hourTips}
          labelSteps={[3, 6, 12]}
          note={(p) => `Busiest hour: ${p}.`}
        />
        <ActivityCard
          title="Daily activity"
          series={s.by_day_of_month}
          labels={DAYS}
          tipLabels={DAY_TIPS}
          labelSteps={[1, 2, 7]}
          note={(p) => `Busiest: ${p.toLowerCase()}.`}
        />
        <ActivityCard
          title="Monthly activity"
          series={s.by_month_of_year}
          labels={labels.months}
          tipLabels={labels.monthTips}
          note={(p) => `Busiest month of the year: ${p}.`}
        />
        <ActivityCard
          title="Day of week"
          series={s.by_weekday}
          labels={labels.weekdays}
          tipLabels={labels.weekdayTips}
          note={(p) => `Busiest day: ${p}.`}
        />
        <ChartCard title="Top equipment">
          <BarList
            title="Top equipment"
            rows={s.cameras.map((c) => ({ label: [c.make, c.model].filter(Boolean).join(' ') || 'Unknown camera', value: c.count }))}
            format={n}
            empty="No camera metadata available."
          />
        </ChartCard>
        <ChartCard title="Countries">
          <BarList
            title="Countries"
            rows={s.countries.map((c) => ({ label: placeText(c.name), value: c.count }))}
            format={n}
            empty="No places yet."
          />
        </ChartCard>
        <ChartCard title="Cities">
          <BarList
            title="Cities"
            rows={s.cities.map((c) => ({ label: placeText(c.name), value: c.count }))}
            format={n}
            empty="No places yet."
          />
        </ChartCard>
      </div>
    </>
  )
}
