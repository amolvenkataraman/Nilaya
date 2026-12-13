// Calendar insights (week / month) from /calendar/insights, on the chart kit: columns per day and weekday, ranked bars
// by category (one hue) and by calendar (each in its own colour, for identity), and a one-hue weekday × hour heat map.
// One switch in the head shows every chart as a table.
import { type ReactNode, useMemo } from 'react'
import { BarList, ChartScope, Columns, HeatGrid, ScaleLegend, TableSwitch } from '../../components/charts'
import { Icon } from '../../components/Icon'
import { Button, QueryView, Segmented } from '../../components/ui'
import { cn } from '../../lib/cn'
import { addDays, dayKey, type FirstDay, fmtDate, fmtHour, inWeekOrder, parseDayKey } from '../../lib/dates'
import { plural } from '../../lib/format'
import { useInsights } from '../../lib/queries'
import type { Insights as InsightsData } from '../../lib/types'
import { pill } from './chips'
import type { InsightsPeriod } from './range'

/** Hours as people say them: "0 h", "45 min", "9.8 h". */
export function hours(h: number): string {
  if (h === 0) return '0 h'
  if (h < 1) return `${Math.round(h * 60)} min`
  return `${Math.round(h * 10) / 10} h`
}

/** Signed delta label: "+9.8 h", "−2 h" (dir 0: no change). */
function delta(cur: number, prev: number, unit = ''): { text: string; dir: 1 | -1 | 0 } {
  const d = Math.round((cur - prev) * 10) / 10
  if (d === 0) return { text: 'same as before', dir: 0 }
  return {
    text: `${d > 0 ? '+' : '−'}${Math.abs(d)}${unit}`,
    dir: d > 0 ? 1 : -1,
  }
}

const WEEKDAYS = Array.from({ length: 7 }, (_, i) => fmtDate(new Date(2026, 10, 2 + i), { weekday: 'short' }))
const HOURS = Array.from({ length: 24 }, (_, h) => fmtHour(new Date(2000, 0, 1, h)))
/** Hour ticks as short as they read: "6a", "12p", or "18" on a 24-hour clock. */
const HOUR_TICKS = HOURS.map((h) => h.replace(/:00/, '').replace(/\s/g, '').toLowerCase().replace(/m$/, ''))

function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="grid gap-2">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-xs font-semibold tracking-[0.04em] text-muted uppercase">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  )
}

const deltaClass = 'inline-flex items-center gap-0.5 text-xs text-muted'

function Delta({ cur, prev, unit, label }: { cur: number; prev: number; unit?: string; label: string }) {
  const d = delta(cur, prev, unit)
  return (
    <span className={deltaClass}>
      {d.dir !== 0 && <Icon name={d.dir > 0 ? 'arrowUp' : 'arrowDown'} size={12} />}
      {d.dir === 0 ? `Same as ${label}` : `${d.text} vs ${label}`}
    </span>
  )
}

function periodLabel(d: InsightsData): string {
  const s = parseDayKey(d.start)
  const e = parseDayKey(d.end)
  if (d.period === 'month') return fmtDate(s, { month: 'long', year: 'numeric' })
  const sameMonth = s.getMonth() === e.getMonth()
  return `${fmtDate(s, { month: 'short', day: 'numeric' })} – ${fmtDate(e, sameMonth ? { day: 'numeric' } : { month: 'short', day: 'numeric' })}`
}

export function InsightsPanel({
  period,
  date,
  weekStart,
  inDrawer,
  onPeriod,
  onDate,
  onClose,
}: {
  period: InsightsPeriod
  date: Date
  weekStart: FirstDay
  /** In the narrow-screen drawer: full width, no side border. */
  inDrawer?: boolean
  onPeriod: (p: InsightsPeriod) => void
  onDate: (d: Date) => void
  onClose: () => void
}) {
  const q = useInsights(period, dayKey(date))
  const prevLabel = period === 'week' ? 'last week' : 'last month'
  const step = (dir: number) => onDate(period === 'week' ? addDays(date, 7 * dir) : new Date(date.getFullYear(), date.getMonth() + dir, 1))
  const today = dayKey(new Date())
  const sk = 'block animate-pulse rounded-xs bg-surface-2'

  return (
    <ChartScope>
      <aside
        className={cn('flex min-h-0 flex-col bg-surface', inDrawer ? 'w-full flex-1' : 'w-92 flex-none border-l border-border')}
        aria-label="Calendar insights"
      >
        <div className="flex items-center gap-2 pt-2.5 pr-2 pb-1.5 pl-4">
          <Icon name="chart" className="text-accent" />
          <h2 className="min-w-0 flex-auto text-base">Insights</h2>
          <TableSwitch />
          <Segmented<InsightsPeriod>
            label="Period"
            value={period}
            onChange={onPeriod}
            options={[
              { value: 'week', label: 'Week' },
              { value: 'month', label: 'Month' },
            ]}
          />
          <Button variant="ghost" size="sm" icon onClick={onClose} aria-label="Close insights">
            <Icon name="x" />
          </Button>
        </div>
        <div className="flex items-center gap-1 border-b border-border pr-2 pb-2 pl-4 text-sm font-medium">
          <Button variant="ghost" size="sm" icon onClick={() => step(-1)} aria-label={`Previous ${period}`}>
            <Icon name="chevronLeft" />
          </Button>
          <span className="min-w-0 flex-auto">{q.data ? periodLabel(q.data) : ' '}</span>
          <Button variant="ghost" size="sm" icon onClick={() => step(1)} aria-label={`Next ${period}`}>
            <Icon name="chevronRight" />
          </Button>
        </div>
        <div
          className={cn(
            'grid flex-1 content-start gap-5 overflow-y-auto px-4 pt-3 pb-6 transition-opacity duration-150',
            q.isPlaceholderData && 'opacity-60',
          )}
        >
          <QueryView
            query={q}
            skeleton={
              <div className="grid gap-2 py-2">
                <span className={cn(sk, 'h-10 w-[45%]')} />
                <span className={cn(sk, 'h-24')} />
                <span className={cn(sk, 'h-32')} />
              </div>
            }
          >
            {(d) => (
              <>
                <div className="flex items-end gap-3">
                  <div className="text-[2rem] leading-none font-[650] tracking-[-0.03em] tabular-nums">{hours(d.totals.hours)}</div>
                  <div className="grid gap-0.5 pb-0.5 text-xs text-muted">
                    <span>scheduled</span>
                    <Delta cur={d.totals.hours} prev={d.previous.hours} unit=" h" label={prevLabel} />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <Tile
                    label="Events"
                    value={String(d.totals.events)}
                    sub={<Delta cur={d.totals.events} prev={d.previous.events} label={prevLabel} />}
                  />
                  <Tile
                    label="Meetings"
                    value={hours(d.totals.meeting_hours)}
                    sub={<Delta cur={d.totals.meeting_hours} prev={d.previous.meeting_hours} unit=" h" label={prevLabel} />}
                  />
                  <Tile
                    label="Focus time"
                    value={hours(d.totals.focus_hours)}
                    sub={<Delta cur={d.totals.focus_hours} prev={d.previous.focus_hours} unit=" h" label={prevLabel} />}
                  />
                  <Tile
                    label="Free days"
                    value={String(d.totals.free_days)}
                    sub={<span className={deltaClass}>{plural(d.totals.deadlines, 'deadline')}</span>}
                  />
                </div>

                <Section
                  title="Hours per day"
                  aside={
                    d.totals.busiest_day && (
                      <span className="text-xs text-muted">
                        Busiest:{' '}
                        {fmtDate(parseDayKey(d.totals.busiest_day.date), {
                          weekday: 'short',
                          month: 'short',
                          day: 'numeric',
                        })}
                      </span>
                    )
                  }
                >
                  <Columns
                    title="Hours per day"
                    series={[{ name: 'Hours', values: d.per_day.map((p) => p.hours) }]}
                    labels={d.per_day.map((p) =>
                      period === 'week' ? fmtDate(parseDayKey(p.date), { weekday: 'narrow' }) : String(parseDayKey(p.date).getDate()),
                    )}
                    format={hours}
                    tipTitle={(i) =>
                      fmtDate(parseDayKey(d.per_day[i].date), {
                        weekday: 'short',
                        month: 'short',
                        day: 'numeric',
                      })
                    }
                    tipRows={(i) => [{ value: plural(d.per_day[i].events, 'event') }]}
                    marker={markerIndex(d.per_day.findIndex((p) => p.date === today))}
                    labelSteps={[1, 7]}
                    height={150}
                    empty="Nothing scheduled."
                  />
                </Section>

                {period === 'month' && (
                  <Section title="By weekday">
                    <Columns
                      title="Hours by weekday"
                      series={[
                        {
                          name: 'Hours',
                          values: inWeekOrder(d.by_weekday, weekStart),
                        },
                      ]}
                      labels={inWeekOrder(WEEKDAYS, weekStart)}
                      format={hours}
                      height={130}
                      empty="Nothing scheduled."
                    />
                  </Section>
                )}

                {d.by_category.length > 0 && (
                  <Section title="By category">
                    <BarList
                      title="Hours by category"
                      rows={d.by_category.slice(0, 7).map((c) => ({
                        label: c.label,
                        value: c.hours,
                        detail: `over ${plural(c.events, 'event')}`,
                      }))}
                      format={hours}
                    />
                  </Section>
                )}

                {d.by_calendar.length > 0 && (
                  <Section title="By calendar">
                    <BarList
                      title="Hours by calendar"
                      rows={d.by_calendar.map((c) => ({
                        label: c.name,
                        value: c.hours,
                        color: c.colour,
                        detail: `over ${plural(c.events, 'event')}`,
                      }))}
                      format={hours}
                    />
                  </Section>
                )}

                <Section
                  title="When you're busy"
                  aside={
                    d.totals.typical_start && (
                      <span className="text-xs text-muted">
                        Typical day {d.totals.typical_start}–{d.totals.typical_end}
                      </span>
                    )
                  }
                >
                  <BusyHours heat={d.heat} weekStart={weekStart} />
                </Section>

                <Section title="More">
                  <dl className="m-0 grid gap-1.5 text-sm [&_dd]:m-0 [&_dd]:font-medium [&_dt]:text-muted [&>div]:flex [&>div]:justify-between [&>div]:gap-2">
                    <div>
                      <dt>Average event</dt>
                      <dd className="tabular-nums">{d.totals.avg_minutes} min</dd>
                    </div>
                    <div>
                      <dt>Longest</dt>
                      <dd className="tabular-nums">{hours(d.totals.longest_minutes / 60)}</dd>
                    </div>
                    <div>
                      <dt>Evenings (after 6 PM)</dt>
                      <dd className="tabular-nums">{hours(d.totals.evening_hours)}</dd>
                    </div>
                    <div>
                      <dt>Weekends</dt>
                      <dd className="tabular-nums">{hours(d.totals.weekend_hours)}</dd>
                    </div>
                    <div>
                      <dt>Early (before 8 AM)</dt>
                      <dd className="tabular-nums">{hours(d.totals.early_hours)}</dd>
                    </div>
                    <div>
                      <dt>All-day events</dt>
                      <dd className="tabular-nums">{d.totals.all_day}</dd>
                    </div>
                    <div>
                      <dt>Deadlines</dt>
                      <dd className="tabular-nums">
                        {d.totals.deadlines}{' '}
                        <span className="text-muted">
                          ({d.previous.deadlines} {prevLabel})
                        </span>
                      </dd>
                    </div>
                    {d.todos && (
                      <>
                        <div>
                          <dt>Tasks due</dt>
                          <dd className="tabular-nums">{d.todos.due}</dd>
                        </div>
                        <div>
                          <dt>Tasks created</dt>
                          <dd className="tabular-nums">{d.todos.created}</dd>
                        </div>
                        <div>
                          <dt>Overdue now</dt>
                          <dd className={cn('tabular-nums', d.todos.overdue_now && 'text-danger')}>{d.todos.overdue_now}</dd>
                        </div>
                        <div>
                          <dt>Todos done</dt>
                          <dd className="tabular-nums">
                            {d.todos.completed}{' '}
                            <span className="text-muted">
                              ({d.todos.completed_previous} {prevLabel})
                            </span>
                          </dd>
                        </div>
                      </>
                    )}
                    {d.photos != null && (
                      <div>
                        <dt>Photos taken</dt>
                        <dd className="tabular-nums">{d.photos}</dd>
                      </div>
                    )}
                  </dl>
                  {d.top_locations.length > 0 && (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {d.top_locations.map((l) => (
                        <span key={l.name} className={pill}>
                          <Icon name="pin" size={11} className="text-muted" />
                          {l.name}
                          <span className="text-muted tabular-nums">{l.count}</span>
                        </span>
                      ))}
                    </div>
                  )}
                </Section>
              </>
            )}
          </QueryView>
        </div>
      </aside>
    </ChartScope>
  )
}

/** The weekday × hour heat map, weekdays in the account's order. */
function BusyHours({ heat, weekStart }: { heat: number[][]; weekStart: FirstDay }) {
  const days = useMemo(() => inWeekOrder(WEEKDAYS, weekStart), [weekStart])
  const values = useMemo(() => inWeekOrder(heat, weekStart), [heat, weekStart])
  return (
    <>
      <HeatGrid
        title="Busy hours by weekday"
        rows={days}
        cols={HOUR_TICKS}
        values={values}
        format={hours}
        tipTitle={(r, c) => `${days[r]} ${HOURS[c]}`}
        colSteps={[3, 6, 12]}
      />
      <ScaleLegend levels={5} />
    </>
  )
}

/** -1 (not in this period) → no marker. */
const markerIndex = (i: number) => (i < 0 ? undefined : i)

function Tile({ label, value, sub }: { label: string; value: string; sub: ReactNode }) {
  return (
    <div className="grid min-w-0 gap-px rounded-sm border border-border bg-bg px-2.5 py-2">
      <span className="text-xs text-muted">{label}</span>
      <span className="text-md font-semibold tabular-nums">{value}</span>
      {sub}
    </div>
  )
}
