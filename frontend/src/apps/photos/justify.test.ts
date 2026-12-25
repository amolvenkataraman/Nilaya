import { describe, expect, it } from 'vitest'
import { justify, shelve } from './justify'

describe('justified rows', () => {
  it('fills full rows exactly and leaves the last row at target height', () => {
    const rows = justify([1.5, 1, 0.75, 1.33, 1, 1, 2], 1000, 200, 4)
    for (const row of rows.slice(0, -1)) {
      const w = row.boxes.reduce((s, b) => s + b.width, 0) + 4 * (row.boxes.length - 1)
      expect(w).toBe(1000)
      expect(row.height).toBeLessThanOrEqual(200)
    }
    expect(rows.at(-1)!.height).toBeLessThanOrEqual(200)
    expect(rows.flatMap((r) => r.boxes.map((b) => b.index))).toEqual([0, 1, 2, 3, 4, 5, 6])
  })

  it('puts quiet sections side by side, in order, and leaves busy ones alone', () => {
    const rows = [[1.5], [0.75], [1.5], [1.5], [1, 1.5, 1.33, 1.5, 1], [1.5]].map((a) => justify(a, 1000, 200, 4))
    const slots = shelve(rows, 1000, 4, 20, 180)
    // 300 + 20 + 180 (150 widened for its header) + 20 + 300 = 820; a fourth doesn't fit
    expect(slots.slice(0, 4)).toEqual([
      { left: 0, width: 300, first: true },
      { left: 320, width: 180, first: false },
      { left: 520, width: 300, first: false },
      { left: 0, width: 300, first: true },
    ])
    expect(slots[4]).toEqual({ left: 0, width: 1000, first: true }) // two rows
    expect(slots[5].first).toBe(true) // never beside two rows
  })
})
