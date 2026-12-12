// The habit form's pickers: weekday toggles (schedule and reminder days), the icon grid and the "Start from"
// template chips.
import type { ReactNode } from 'react'
import { asIcon } from '../../components/Icon'
import { cn } from '../../lib/cn'
import { inWeekOrder } from '../../lib/dates'
import { usePreferences } from '../../lib/preferences'
import { HABIT_ICONS, HabitIcon } from './HabitBadge'
import { type HabitTemplate, TEMPLATES } from './habitForm'
import { WEEKDAY_LETTERS, WEEKDAY_NAMES } from './habitRules'

const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6] // bit numbers, Monday first

/** Seven toggles over a weekday bitmask (bit 0 Monday), in the account's week order. */
export function DayPicker({ value, onChange, label }: { value: number; onChange: (v: number) => void; label: string }) {
  const order = inWeekOrder(WEEKDAYS, usePreferences().week_start)
  return (
    <fieldset className="m-0 flex min-w-0 gap-1 border-0 p-0" aria-label={label}>
      {order.map((i) => {
        const l = WEEKDAY_LETTERS[i]
        const on = !!((value >> i) & 1)
        return (
          <button
            key={WEEKDAY_NAMES[i]}
            type="button"
            className={cn(
              'size-8 rounded-full border text-xs font-semibold',
              on ? 'border-accent bg-accent text-accent-fg' : 'border-border bg-surface text-muted',
            )}
            aria-pressed={on}
            aria-label={WEEKDAY_NAMES[i]}
            title={WEEKDAY_NAMES[i]}
            onClick={() => onChange(value ^ (1 << i))}
          >
            {l}
          </button>
        )
      })}
    </fieldset>
  )
}

/** The habit's icon, or '' for its first letter. */
export function IconGrid({ value, name, onChange }: { value: string; name: string; onChange: (icon: string) => void }) {
  return (
    <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Icon">
      <IconOption on={!value} label="Letter" onPick={() => onChange('')}>
        <span className="font-semibold">{(name.trim()[0] ?? 'A').toUpperCase()}</span>
      </IconOption>
      {HABIT_ICONS.map((i) => (
        <IconOption key={i} on={value === i} label={i} onPick={() => onChange(i)}>
          <HabitIcon name={i} />
        </IconOption>
      ))}
    </div>
  )
}

function IconOption({ on, label, onPick, children }: { on: boolean; label: string; onPick: () => void; children: ReactNode }) {
  return (
    // biome-ignore lint/a11y/useSemanticElements: a swatch-style picker, like the shared ColourPicker
    <button
      type="button"
      role="radio"
      aria-checked={on}
      aria-label={label === 'Letter' ? undefined : label}
      title={label}
      className={cn(
        'grid size-8 place-items-center rounded-sm border text-xs font-bold',
        on ? 'border-accent bg-accent-soft text-accent' : 'border-border bg-surface text-muted',
      )}
      onClick={onPick}
    >
      {children}
    </button>
  )
}

/** One chip per template, tinted with its colour; the one whose name the form has is pressed. */
export function TemplateChips({ name, onPick }: { name: string; onPick: (t: HabitTemplate) => void }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {TEMPLATES.map((t) => {
        const on = name === t.name
        return (
          <button
            key={t.name}
            type="button"
            className={cn(
              'inline-flex h-7.5 items-center gap-1.5 rounded-full border px-3 py-0 text-xs font-medium text-fg',
              '[&_svg]:text-(--hc) dark:[&_svg]:text-[color-mix(in_srgb,var(--hc)_70%,white)]',
              on
                ? 'border-(--hc) bg-[color-mix(in_srgb,var(--hc)_14%,var(--app-surface))]'
                : 'border-border bg-surface hover:border-[color-mix(in_srgb,var(--hc)_50%,var(--app-border))] hover:bg-[color-mix(in_srgb,var(--hc)_8%,var(--app-surface))]',
            )}
            style={{ ['--hc' as string]: t.colour }}
            aria-pressed={on}
            onClick={() => onPick(t)}
          >
            <HabitIcon name={asIcon(t.icon)} size={0.875} />
            {t.name}
          </button>
        )
      })}
    </div>
  )
}
