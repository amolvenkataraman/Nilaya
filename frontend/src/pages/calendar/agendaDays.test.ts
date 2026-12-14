import { describe, expect, it } from 'vitest'
import type { AgendaItem } from '../../lib/types'
import { agendaSections } from './agendaDays'

const item = (id: string, kind: AgendaItem['kind'], start: string, end: string | null = null) =>
  ({ id, kind, start_at: start, end_at: end, start_on: null, end_on: null }) as unknown as AgendaItem

describe('agenda sections', () => {
  it('puts only deadlines and tasks under Overdue; an event still on from yesterday is today', () => {
    const now = Date.parse('2026-11-10T00:30:00Z')
    const { overdue, groups } = agendaSections(
      [
        item('late', 'deadline', '2026-11-09T17:00:00Z'),
        item('party', 'event', '2026-11-09T22:00:00Z', '2026-11-10T02:00:00Z'),
        item('lunch', 'event', '2026-11-10T12:00:00Z', '2026-11-10T13:00:00Z'),
      ],
      'UTC',
      now,
    )
    expect(overdue.map((i) => i.id)).toEqual(['late'])
    expect(groups.map((g) => [g.key, g.items.map((i) => i.id)])).toEqual([['2026-11-10', ['party', 'lunch']]])
  })
})
