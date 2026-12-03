// The habit form's values and how they map to and from the API: blank and from a habit, the "Start from"
// templates, and the request body with its validation. Kept apart from HabitDialog so the dialog is only layout.
import type { Goal, Habit, HabitInput, Kind, Period, Schedule } from './api'

export interface HabitForm {
  name: string
  description: string
  colour: string
  icon: string
  kind: Kind
  unit: string
  goal: Goal
  target: string
  period: Period
  schedule: Schedule
  weekdays: number
  interval: string
  start_date: string
  end_date: string
  reminder: boolean
  reminder_time: string
  reminder_days: number
}

export const blankHabit = (startDate: string): HabitForm => ({
  name: '',
  description: '',
  colour: '',
  icon: '',
  kind: 'yesno',
  unit: '',
  goal: 'at_least',
  target: '1',
  period: 'day',
  schedule: 'daily',
  weekdays: 127,
  interval: '2',
  start_date: startDate,
  end_date: '',
  reminder: false,
  reminder_time: '20:00',
  reminder_days: 127,
})

export const fromHabit = (h: Habit): HabitForm => ({
  name: h.name,
  description: h.description,
  colour: h.colour,
  icon: h.icon,
  kind: h.kind,
  unit: h.unit,
  goal: h.goal,
  target: String(h.target),
  period: h.period,
  schedule: h.schedule,
  weekdays: h.weekdays,
  interval: String(h.interval),
  start_date: h.start_date,
  end_date: h.end_date ?? '',
  reminder: !!h.reminder_time,
  reminder_time: h.reminder_time?.slice(0, 5) ?? '20:00',
  reminder_days: h.reminder_days,
})

export type HabitTemplate = Partial<Omit<HabitForm, 'target'>> & { name: string; target?: number }

/** "Start from" templates, the same list the classic editor had. */
export const TEMPLATES: HabitTemplate[] = [
  { name: 'Drink water', kind: 'measurable', unit: 'glasses', target: 8, icon: 'drop', colour: '#2a78d6' },
  { name: 'Read', kind: 'measurable', unit: 'minutes', target: 20, icon: 'book', colour: '#6250d6' },
  { name: 'Exercise', kind: 'yesno', target: 3, period: 'week', icon: 'dumbbell', colour: '#eb6834' },
  { name: 'No sugar', kind: 'measurable', unit: 'servings', goal: 'at_most', target: 0, icon: 'ban', colour: '#e34948' },
  { name: 'Meditate', kind: 'yesno', icon: 'leaf', colour: '#1baf7a' },
  { name: 'Walk', kind: 'measurable', unit: 'steps', target: 8000, icon: 'run', colour: '#008300' },
  { name: 'Journal', kind: 'yesno', schedule: 'weekdays', weekdays: 0b0011111, icon: 'pen', colour: '#eda100' },
  { name: 'Sleep by 11', kind: 'yesno', icon: 'moon', colour: '#e87ba4' },
]

/** A template over a blank form (keeping its start date). */
export const fromTemplate = (f: HabitForm, { target, ...t }: HabitTemplate): HabitForm => ({
  ...blankHabit(f.start_date),
  ...t,
  target: String(target ?? 1),
})

/** Yes/no: "1 time a week" is rarely meant; start a week at 3 like the classic editor, and keep within the period. */
export function withPeriod(f: HabitForm, period: Period): HabitForm {
  if (f.kind !== 'yesno') return { ...f, period }
  const n = Number(f.target) || 1
  const target = period === 'day' ? 1 : period === 'week' && n <= 1 ? 3 : Math.min(period === 'week' ? 7 : 31, Math.max(1, n))
  return { ...f, period, target: String(target) }
}

/** The request body, or what's wrong with the form. */
export function habitBody(f: HabitForm): HabitInput | string {
  if (!f.name.trim()) return 'Give the habit a name.'
  const target = Number(f.target)
  if (!(target > 0) && f.goal === 'at_least' && !(f.kind === 'yesno' && f.period === 'day')) return 'The target must be more than 0.'
  return {
    name: f.name.trim(),
    description: f.description,
    colour: f.colour,
    icon: f.icon,
    kind: f.kind,
    unit: f.kind === 'measurable' ? f.unit.trim() : '',
    goal: f.kind === 'yesno' ? 'at_least' : f.goal,
    target: f.kind === 'yesno' && f.period === 'day' ? 1 : target,
    period: f.period,
    schedule: f.schedule,
    weekdays: f.weekdays,
    interval: Math.max(1, Number(f.interval) || 1),
    start_date: f.start_date || null,
    end_date: f.end_date || null,
    reminder_time: f.reminder ? f.reminder_time + ':00' : null,
    reminder_days: f.reminder_days,
  }
}
