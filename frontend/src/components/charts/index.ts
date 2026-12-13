// Nilaya's chart kit (docs/CHARTS.md). Pick the form by the data's job: magnitude over time or categories → Columns;
// a trend → LineChart; named things compared → BarList; a grid of magnitudes → HeatGrid / CalendarHeat; one whole in
// parts → SegmentedBar; one ratio → Meter / Ring. Put charts in a ChartCard (or a ChartScope with a TableSwitch) so
// their table view is one click away.
export { BarList, type BarRow } from './BarList'
export { ChartCard, Legend, type LegendItem, Swatch, TableSwitch } from './ChartCard'
export { Columns, type Series } from './Columns'
export { Meter, type Part, Ring, SegmentedBar } from './Figures'
export { ChartScope, type TipRow } from './Frame'
export { CalendarHeat, type Day, HeatGrid, ScaleLegend } from './HeatGrid'
export { LineChart } from './LineChart'
export { binSums } from './scale'
export { ACCENT, MUTED, ramp, SERIES, series, tint } from './tokens'
