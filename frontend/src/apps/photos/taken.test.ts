import { describe, expect, it } from 'vitest'
import { fmtTime } from '@nilaya/sdk'
import { takenDate } from './taken'

describe('takenDate', () => {
  it("reads the photo's own clock whatever this browser's zone, on both sides of a clock change", () => {
    // 12:30 in Toronto, summer (UTC-4) and winter (UTC-5)
    for (const iso of ['2026-07-09T16:30:00Z', '2026-12-09T17:30:00Z']) {
      const d = takenDate(iso, 'America/Toronto')
      expect([d.getHours(), d.getMinutes()]).toEqual([12, 30])
      expect(fmtTime(d)).toContain('30')
    }
  })
})
