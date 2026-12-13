// The habit page's charts on the chart kit, in the habit's colour (--hc): the year as a calendar heat map (one column
// per week from the account's first day of the week, four levels plus skipped and not scheduled), habit strength over
// time, and completion by weekday.
import { useMemo } from 'react'
import { CalendarHeat, Columns, type Day, LineChart, ScaleLegend } from '../../components/charts'
import { addDays, type FirstDay, fmtDate, inWeekOrder, parseDayKey } from '../../lib/dates'
import { usePreferences } from '../../lib/preferences'
import type { Habit, Stats } from './api'
import { fmtNum, WEEKDAY_LETTERS } from './habitRules'

const HC = 'var(--hc)'
/** Row labels by Date#getDay (only Monday, Wednesday and Friday are shown). */
const DAY_LETTER: Record<number, string> = { 1: 'M', 3: 'W', 5: 'F' }

export function Heatmap({ stats, habit }: { stats: Stats; habit: Habit }) {
  const { start, levels, values } = stats.heatmap
  const firstDay = usePreferences().week_start
  const days = useMemo(() => {
    const first = parseDayKey(start)
    const unit = habit.kind === 'measurable' && habit.unit ? ` ${habit.unit}` : ''
    const out: Day[] = []
    Array.from(levels).forEach((ch, i) => {
      if (ch === '-') return // before the habit started: no cell
      const v = values[i]
      const level = ch === 's' ? 'skip' : ch === 'o' ? 'off' : Number(ch)
      const text = ch === 's' ? 'skipped' : ch === 'o' ? 'not scheduled' : v ? fmtNum(v) + unit : 'not done'
      out.push({ date: addDays(first, i), level, text })
    })
    return out
  }, [start, levels, values, habit.kind, habit.unit])
  if (!days.length) return <p className="py-6 text-center text-sm text-muted">No history yet.</p>
  return (
    <div className="grid gap-2">
      <CalendarHeat
        title={`${habit.name}: daily history for the last year`}
        days={days}
        levels={4}
        color={HC}
        firstDay={firstDay}
        rowLabels={Array.from({ length: 7 }, (_, r) => DAY_LETTER[(firstDay + r) % 7] ?? '')}
      />
      <ScaleLegend levels={4} color={HC}>
        <span className="inline-flex items-center gap-1">
          <i className="inline-block size-2.75 rounded-[2px] bg-[repeating-linear-gradient(45deg,var(--chart-axis)_0_1px,var(--app-surface-2)_1px_3px)]" />
          Skipped
        </span>
      </ScaleLegend>
    </div>
  )
}

export function ScoreTrend({ points }: { points: { date: string; score: number }[] }) {
  const data = useMemo(() => points.slice(-120), [points])
  if (data.length < 2) return <div className="p-4 text-sm text-muted">Check in for a few days to see a trend.</div>
  return (
    <LineChart
      title="Habit strength over time, out of 100"
      labels={data.map((p) => fmtDate(parseDayKey(p.date)))}
      series={[{ name: 'Strength', values: data.map((p) => p.score), color: HC }]}
      format={(v) => String(Math.round(v))}
      tipTitle={(i) => fmtDate(parseDayKey(data[i].date), { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })}
      domain={[0, 100]}
      labelFrom="end"
      height={140}
    />
  )
}

export function WeekdayRates({ stats, firstDay }: { stats: Stats; firstDay: FirstDay }) {
  return (
    <Columns
      title="Completion by weekday"
      labels={inWeekOrder(WEEKDAY_LETTERS, firstDay)}
      series={[
        {
          name: 'Completion',
          values: inWeekOrder(
            stats.weekdays.map((w) => (w.rate == null ? null : w.rate * 100)),
            firstDay,
          ),
          color: HC,
        },
      ]}
      format={(v) => `${Math.round(v)}%`}
      tipRows={(i) => {
        const w = inWeekOrder(stats.weekdays, firstDay)[i]
        return [{ value: `${w.done} of ${w.judged} days` }]
      }}
      max={100}
      axis={false}
      height={110}
      empty="No days done yet."
    />
  )
}
