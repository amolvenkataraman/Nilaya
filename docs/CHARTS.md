# Charts

Every chart in the web app comes from one kit, `frontend/src/components/charts/`: plain SVG and HTML, no chart
library. Apps import it from `@nilaya/sdk/charts`, which re-exports the kit; the shell imports
`components/charts` directly.

## Pick the form by the data's job

| The data | Use |
|---|---|
| Magnitude per category or period (hours per day, uploads per month), one series or stacked | `Columns` |
| A trend over even steps (habit strength) | `LineChart` |
| Named things compared (cameras, countries, calendars), largest first | `BarList` |
| A grid of magnitudes (hours × weekdays) | `HeatGrid` |
| One level per day over months (a habit's year) | `CalendarHeat` |
| One whole in a few parts, read beside its figures (storage split, place statuses) | `SegmentedBar` |
| One ratio (strength, done of total) | `Meter`, or `Ring` with a figure inside |
| A single number | not a chart: a tile |

Put charts in a `ChartCard` (title, controls, legend, note) or, where the layout has no card, wrap them in a
`ChartScope` and put a `TableSwitch` somewhere inside it. The switch shows every chart in the scope as a table.

```tsx
<ChartCard title="Upload history" actions={<RangeSelect />} legend={[{ label: 'Photos', color: series(0) }, …]}>
  <Columns
    title="Upload history"
    labels={months}                       // short x labels, thinned to fit
    series={[{ name: 'Photos', values: photos }, { name: 'Videos', values: videos }]}  // 2+ = stacked
    format={n}
    tipTitle={(i) => fullMonth[i]}        // readout heading
    tipRows={(i) => [{ value: '0:07:36 of video' }]}
    labelFrom="end"                       // series that end now keep their newest label
  />
</ChartCard>
```

## What every chart does for you

- Measures its real width (`lib/useSize`, a ResizeObserver) and draws in pixels, so marks stay crisp from 390px phones to 4K.
- Loading (`loading`) and empty states (`empty`, shown when there is nothing to draw) at the chart's own height.
- Hover, touch and keyboard read the same values: the chart is focusable, arrow keys step (and announce) the readout,
  Escape clears it. Hit targets are the whole column slot, row or cell, not just the painted mark.
- A table twin: always present for screen readers, and shown in place of the chart by the `TableSwitch`.
- Transitions are short and switch off under `prefers-reduced-motion` (base.css).

## The palette, and why

Colours are CSS variables in `frontend/src/styles/charts.css` (light and dark each have their own chosen steps);
`tokens.ts` maps them to roles and holds the mark sizes. Never write a hex in a chart.

| Slot | Hue | Light | Dark |
|---|---|---|---|
| 1 | teal | `#0894a0` | `#02abb8` |
| 2 | orange | `#cf5c00` | `#db640e` |
| 3 | violet | `#8d6bee` | `#9270f4` |
| 4 | amber | `#d79700` | `#c18703` |
| 5 | magenta | `#e567a5` | `#e768a6` |
| 6 | green | `#05893e` | `#079343` |
| 7 | blue | `#4081e1` | `#498beb` |
| 8 | red | `#df504d` | `#e55551` |

- **Slot 1 is Nilaya's teal**, so a one-series chart reads as the app. Orange opposite it makes the most common pair
  (photos and videos) as distinct as it can be.
- **The order is the colour-blind safety.** It was chosen by trying every order of these hues and keeping the one
  whose neighbours stay furthest apart under protanopia and deuteranopia. Checked with the dataviz palette validator
  against the app's own chart surfaces (`#ffffff`, `#171e26`): worst neighbouring pair ΔE 14.8 light / 13.8 dark
  (target ≥ 8), normal vision ≥ 21, and slots 1–3 also stay apart as a set. Light amber is under 3:1 on white, so a
  chart using slot 4 keeps its values in text or the table.
- **Assign slots in order and keep them with the entity**: photos are slot 1 and videos slot 2 on every Photos page,
  whatever the filter. There is no ninth hue: `series(8)` is the context grey, for "Other".
- **Magnitude is one hue**, mixed into the surface from a faint wash up to the hue itself (`ramp`), so it flips with
  the theme and works for any entity colour (a habit's, a calendar's). Nothing is the empty step, never the lightest
  shade. `tint` is a lighter step of an entity's hue for a part of it (RAW files beside photos).
- **Entities that already have a colour keep it** (calendars, habits, place statuses).
- **Status colours** (`--app-success`, `--app-warning`, `--app-danger`) only mean good or bad, always with a word or an icon.
- **Text never wears a series colour**: labels, values and legends use the text tokens; a swatch beside them carries the identity.

To change the palette, edit `charts.css` and re-run the validator for both modes (from the dataviz skill):

```
node validate_palette.js "#0894a0,#cf5c00,…" --mode light --surface "#ffffff"
node validate_palette.js "#02abb8,#db640e,…" --mode dark --surface "#171e26"
```

## Marks

Columns are at most 24px wide with a 4px rounded data end, square on the baseline, a 2px surface gap between stacked
parts and neighbouring cells; lines are 2px with an 8px end dot on a 2px surface ring; a lone line gets a 10% wash.
Gridlines are solid hairlines one step off the surface. One value is labelled directly (the tallest column, a line's
last point); the axis, readout and table carry the rest. One axis per chart, never two.
