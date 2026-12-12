// The chart kit's pure logic: ticks, tick labels, column layout, label thinning, levels, bins, line gaps, the
// crosshair snap, the calendar grid, the ramp and the column path.
import { describe, expect, it } from 'vitest'
import { areaPath, columnPath, linePath } from './paths'
import { binSums, calendarGrid, columnLayout, fitLabels, labelEvery, labelShown, level, nearest, niceTicks, runs, tickText } from './scale'
import { ramp, SIZE, series } from './tokens'

describe('niceTicks', () => {
  it('steps by 1, 2, 2.5 or 5 × 10ⁿ and covers the top', () => {
    expect(niceTicks(0, 9.3, 3)).toEqual([0, 5, 10])
    expect(niceTicks(0, 13_400, 3)).toEqual([0, 5000, 10_000, 15_000])
    expect(niceTicks(0, 100, 2)).toEqual([0, 50, 100])
    expect(niceTicks(0, 0.7, 3)).toEqual([0, 0.25, 0.5, 0.75])
  })
  it('starts below a non-zero low and keeps float noise out', () => {
    expect(niceTicks(62.3, 71.8, 3)).toEqual([60, 65, 70, 75])
    expect(niceTicks(0, 0.3, 3)).toEqual([0, 0.1, 0.2, 0.3])
  })
  it('survives a flat or empty range', () => {
    expect(niceTicks(0, 0)).toEqual([0, 0.25, 0.5, 0.75, 1])
    expect(niceTicks(5, 5, 2).at(-1)).toBeGreaterThan(5)
    expect(niceTicks(Number.NaN, 3)).toEqual([0, 1])
  })
})

describe('tickText', () => {
  it('writes numbers in full under 10,000 and compact past it, one style per axis', () => {
    expect(tickText(5000, 7500)).toBe((5000).toLocaleString())
    expect(tickText(5000, 15_000)).toBe(new Intl.NumberFormat(undefined, { notation: 'compact' }).format(5000))
    expect(tickText(1_200_000, 2_000_000)).toBe(
      new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(1_200_000),
    )
  })
})

describe('columnLayout', () => {
  it('caps a column at 24px and centres it in its slot', () => {
    const c = columnLayout(7, 700)
    expect(c.bar).toBe(SIZE.bar)
    expect(c.x(0)).toBe(38)
    expect(c.mid(6)).toBe(650)
  })
  it('always leaves the surface gap between neighbours', () => {
    for (const n of [12, 31, 60, 120]) {
      const c = columnLayout(n, 330)
      if (c.slot > 3) expect(c.slot - c.bar).toBeGreaterThanOrEqual(SIZE.gap - 1e-9)
    }
  })
  it('has nothing to lay out for no columns', () => {
    expect(columnLayout(0, 300).slot).toBe(0)
  })
})

describe('labels', () => {
  const days = Array.from({ length: 31 }, (_, i) => String(i + 1))
  it('labels every column when they fit and thins them when they would collide', () => {
    expect(labelEvery(['Mon', 'Tue'], 60)).toBe(1)
    expect(labelEvery(days, 10.5)).toBe(2)
    expect(labelEvery(days, 9)).toBe(3)
    expect(labelEvery(days, 10.5, [1, 7, 14])).toBe(7)
  })
  it('counts from the end for series that end now', () => {
    const shown = days.map((_, i) => i).filter((i) => labelShown(i, 31, 7, 'end'))
    expect(shown).toEqual([2, 9, 16, 23, 30])
    expect(days.map((_, i) => i).filter((i) => labelShown(i, 31, 7))).toEqual([0, 7, 14, 21, 28])
  })
})

describe('level', () => {
  it('keeps zero for nothing and gives any value at least the first step', () => {
    expect(level(0, 10, 5)).toBe(0)
    expect(level(0.01, 10, 5)).toBe(1)
    expect(level(10, 10, 5)).toBe(5)
    expect(level(6, 10, 5)).toBe(3)
    expect(level(4, 0, 5)).toBe(0)
  })
})

describe('binSums', () => {
  const v = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
  it('aligns groups to the end, so the last one ends today', () => {
    expect(binSums(v, 7)).toEqual([
      { start: 0, end: 2, sum: 6 },
      { start: 3, end: 9, sum: 49 },
    ])
  })
  it('or to the start', () => {
    expect(binSums(v, 4, 'start').map((b) => b.sum)).toEqual([10, 26, 19])
  })
  it('returns nothing for a bad size', () => {
    expect(binSums(v, 0)).toEqual([])
  })
})

describe('lines', () => {
  it('splits at missing values so a gap stays a gap', () => {
    expect(runs([1, 2, null, 4, Number.NaN, 6, 7])).toEqual([[0, 1], [3], [5, 6]])
    const x = (i: number) => i * 10
    const y = (v: number) => 100 - v
    expect(linePath([1, null, 3, 4], x, y)).toBe('M0,99M20,97L30,96')
    // A lone point has no area under it.
    expect(areaPath([1, null, 3, 4], x, y, 100)).toBe('M20,100L20,97L30,96L30,100Z')
  })
  it('snaps the crosshair to the nearest point', () => {
    expect(nearest(0, 5, 400)).toBe(0)
    expect(nearest(149, 5, 400)).toBe(1)
    expect(nearest(151, 5, 400)).toBe(2)
    expect(nearest(-30, 5, 400)).toBe(0)
    expect(nearest(900, 5, 400)).toBe(4)
    expect(nearest(50, 1, 400)).toBe(0)
  })
})

describe('columnPath', () => {
  it('rounds only the data end and stays square on the baseline', () => {
    expect(columnPath(0, 10, 20, 50, 4)).toBe('M0,60V14Q0,10 4,10H16Q20,10 20,14V60Z')
  })
  it('shrinks the corner for a short or narrow column and draws nothing for zero', () => {
    expect(columnPath(0, 10, 20, 2, 4)).toBe('M0,12V12Q0,10 2,10H18Q20,10 20,12V12Z')
    expect(columnPath(0, 10, 20, 0, 4)).toBe('')
    expect(columnPath(0, 10, 20, 5, 0)).toBe('M0,15V10H20V15Z')
  })
})

describe('calendarGrid', () => {
  it('puts each day in its week column and weekday row', () => {
    // Wed 1 Jan 2025, weeks starting Monday: the 1st sits in row 2 of the first column.
    const g = calendarGrid(new Date(2025, 0, 1), 365, 1)
    expect(g.lead).toBe(2)
    expect(g.at(0)).toEqual({ col: 0, row: 2 })
    expect(g.at(5)).toEqual({ col: 1, row: 0 })
    expect(g.weeks).toBe(53)
  })
  it('names each month over its first whole week', () => {
    const g = calendarGrid(new Date(2025, 0, 1), 90, 0)
    expect(g.months.map((m) => [m.col, m.date.getMonth(), m.date.getDate()])).toEqual([
      [1, 0, 5],
      [5, 1, 2],
      [9, 2, 2],
    ])
  })
})

describe('colour tokens', () => {
  it('folds a ninth series into the context grey instead of a new hue', () => {
    expect(series(0)).toBe('var(--chart-1)')
    expect(series(7)).toBe('var(--chart-8)')
    expect(series(8)).toBe('var(--chart-muted)')
  })
  it('ramps from a wash of the hue up to the hue itself, with an empty step for nothing', () => {
    expect(ramp(0)).toBe('var(--app-surface-2)')
    expect(ramp(0.2, 'red')).toBe('color-mix(in oklab, red 32%, var(--app-surface))')
    expect(ramp(1, 'red')).toBe('color-mix(in oklab, red 100%, var(--app-surface))')
    expect(ramp(3, 'red')).toBe(ramp(1, 'red'))
  })
})

describe('fitLabels', () => {
  it('keeps labels in priority order and drops any that would touch one already kept', () => {
    const span = (i: number) => [i * 30, i * 30 + 28] as const
    expect([...fitLabels([3, 2, 1, 0], span, 6)]).toEqual([3, 1])
    // An edge label pulled inward to fit wins over its neighbour when it comes first.
    expect([...fitLabels([2, 1], (i) => (i === 2 ? [40, 70] : [20, 50]))]).toEqual([2])
  })
})
