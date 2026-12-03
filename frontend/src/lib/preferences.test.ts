import { describe, expect, it } from 'vitest'
import { userDayKey, userDayStart } from './preferences'

const rule = (startMin: number, tz?: string) => ({ startMin, tz })

describe('userDayKey', () => {
  it('puts the hours before the day start on the day before', () => {
    const lateNight = new Date(2026, 10, 21, 1, 30)
    expect(userDayKey(lateNight, rule(300))).toBe('2026-11-20')
    expect(userDayKey(new Date(2026, 10, 21, 5), rule(300))).toBe('2026-11-21')
    expect(userDayKey(lateNight, rule(0))).toBe('2026-11-21') // midnight days
  })

  it("reckons in the account's zone, not the browser's", () => {
    const at = new Date('2026-11-21T03:00:00Z') // 12:00 in Tokyo, 22:00 the evening before in New York
    expect(userDayKey(at, rule(300, 'Asia/Tokyo'))).toBe('2026-11-21')
    expect(userDayKey(at, rule(300, 'America/New_York'))).toBe('2026-11-20')
    expect(userDayStart(new Date(2026, 10, 21), rule(300, 'Asia/Tokyo')).toISOString()).toBe('2026-11-20T20:00:00.000Z')
  })
})
