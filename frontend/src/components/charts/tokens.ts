// The chart kit's constants: colour roles (CSS variables from styles/charts.css, so light and dark each get their own
// chosen steps) and the mark sizes every chart shares. Colour by job: categorical slots for identity, in fixed order;
// one-hue ramps for magnitude; the app's status tokens for state (always with a word or an icon).

/** Categorical slots 1–8 (index 0–7), assigned in order and kept by the entity, never by its rank. */
export const SERIES = [1, 2, 3, 4, 5, 6, 7, 8].map((i) => `var(--chart-${i})`)

/** Slot i (0-based). Past the eighth there is no new hue: the tail is "Other", in the context grey. */
export const series = (i: number) => SERIES[i] ?? MUTED

/** The colour of a one-series chart. */
export const ACCENT = SERIES[0]

/** Series i's colour: its own, else the accent when it's the only one, else its categorical slot. */
export const seriesColor = (all: readonly { color?: string }[], i: number) => all[i].color ?? (all.length === 1 ? ACCENT : series(i))
/** Context marks: "Other", the rest beside the one that matters. */
export const MUTED = 'var(--chart-muted)'
export const GRID = 'var(--chart-grid)'
export const AXIS = 'var(--chart-axis)'
/** A cell or bar with nothing in it, so "none" and "a little" never look alike. */
export const EMPTY = 'var(--app-surface-2)'
export const SURFACE = 'var(--app-surface)'
/** Hover band behind the column or row under the pointer (the app's hover wash; `bg-hover` in markup). */
export const HOVER = 'var(--app-overlay)'

/** A step of the one-hue magnitude ramp for t in (0, 1]: the hue mixed into the surface, from a faint wash up to the hue
 *  itself, so the most is always the entity's own colour (light → dark on a light page, dark → light on a dark one,
 *  with no second palette). Works for any hue: the chart teal, a habit's colour. t ≤ 0 is the empty step. */
export function ramp(t: number, color: string = ACCENT): string {
  if (!(t > 0)) return EMPTY
  return `color-mix(in oklab, ${color} ${Math.round(15 + Math.min(1, t) * 85)}%, ${SURFACE})`
}

/** A lighter step of an entity's hue, for a part of it (RAW files beside the photos they belong to). */
export const tint = (color: string) => `color-mix(in oklab, ${color} 45%, ${SURFACE})`

/** The unfilled part of a meter: a light step of its own fill's hue. */
export const track = (color: string) => `color-mix(in oklab, ${color} 18%, ${SURFACE})`

/** Mark and layout sizes, in CSS pixels. */
export const SIZE = {
  /** Thickest a bar or column gets; the rest of its slot stays air. */
  bar: 24,
  /** Rounded data end of a bar (the baseline end stays square). */
  radius: 4,
  /** Surface gap between touching marks (stacked segments, neighbouring cells). */
  gap: 2,
  line: 2,
  /** Marker radius (8px dot) and the surface ring around it. */
  dot: 4,
  ring: 2,
  /** Axis and label text (text-2xs) and an average glyph width at that size, for fitting labels. */
  text: 11,
  glyph: 6.2,
  /** Room under the plot for x labels. */
  xAxis: 20,
  /** Space between the plot and its labels. */
  pad: 8,
  /** Gap between the pointer's mark and the tooltip. */
  tipGap: 10,
} as const
