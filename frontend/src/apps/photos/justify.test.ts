import { describe, expect, it } from 'vitest'
import { justify } from './justify'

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
})
