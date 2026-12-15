import { describe, expect, it } from 'vitest'
import { dragPatch, taskSpan } from './Timeline'
import { dueOn } from './bulk'
import { positionsBetween } from './order'
import { nextTaskState, parseTaskState, serializeTaskState } from './qs'
import { previewQuick } from './quick'

const U = '462e4def-457f-4e97-9482-7eeaa1fdfd71'
const at = (d: number, h: number, m = 0) => new Date(2026, 10, d, h, m).toISOString()
const day = (iso: string | null | undefined) => (iso ? new Date(iso).getDate() : null)

describe('timeline drag', () => {
  it('moves both dates, resizes one edge, and refuses start after due', () => {
    const t = { start: at(4, 9), due: at(6, 23, 59) }
    expect(dragPatch(t, 'move', 2)).toEqual({ start: at(6, 9), due: at(8, 23, 59) })
    expect(dragPatch(t, 'end', -1)).toEqual({ due: at(5, 23, 59) })
    expect(dragPatch(t, 'start', 3)).toBe('The start must be before the due date.')
    // A due-only task gains a 9:00 start when its left edge is dragged.
    expect(dragPatch({ start: null, due: at(6, 23, 59) }, 'start', -2)).toEqual({ start: at(4, 9) })
    expect(taskSpan({ start: null, due: null })).toBeNull()
    expect(taskSpan({ start: at(6, 9), due: at(4, 9) })!.map((d) => d.getDate())).toEqual([4, 6])
  })
})

describe('bulk helpers', () => {
  it('keeps a due time of day, else lands on 23:59', () => {
    const target = new Date(2026, 10, 10)
    expect(new Date(dueOn(at(4, 17, 30), target)!).getHours()).toBe(17)
    expect(day(dueOn(at(4, 17, 30), target))).toBe(10)
    expect(new Date(dueOn(at(4, 23, 59), target)!).getMinutes()).toBe(59)
    expect(dueOn(at(4, 9), null)).toBeNull()
  })
})

import { groupTasks, nestTasks } from './grouping'
import { repeatText } from './recurrence'
import { applyPatch } from './taskPatch'
import { parseMinutes, rescheduleTo, thisWeekend } from './task'
import { treeDrop } from './Sidebar'
import { withFilters } from './params'
import { type Project, rangeGaps, type Task } from '@nilaya/sdk'
import { QueryClient } from '@tanstack/react-query'
import { fitsList, listItems, listTotal, settleTaskLists } from './taskLists'
import { calendarRange } from './calendarRange'

describe('task helpers', () => {
  it('parses time spent and words repeats', () => {
    expect([
      parseMinutes('45m'),
      parseMinutes('1h 30m'),
      parseMinutes('1.5h'),
      parseMinutes('1:30'),
      parseMinutes('90'),
      parseMinutes(''),
      parseMinutes('soon'),
    ]).toEqual([45, 90, 90, 90, 90, 0, null])
    expect(repeatText('after_due', 604800)).toBe('Every week')
    expect(repeatText('after_done', 259200)).toBe('Every 3 days after completion')
    expect(repeatText('monthly', null, true)).toBe('Monthly')
  })
  it('knows whether a new task belongs to the list on screen', () => {
    const t = {
      id: 'a',
      title: 'Pay rent',
      description: '',
      project_id: 'p1',
      parent_id: null,
      due: null,
      done: false,
      favorite: false,
      labels: ['l3'],
      priority: 10,
      assignees: [],
    } as unknown as Task
    expect(fitsList(t, { project: 'p2' })).toBe(false)
    expect(fitsList(t, { project: 'p1', label: 'l3' })).toBe(true)
    expect(fitsList(t, { view: 'today' })).toBe(false)
    expect(fitsList(t, { view: 'nodate', priority_min: 15 })).toBe(false)
    // Server rules: views and loose lists hold open tasks; date windows are [due_after, due_before).
    expect(fitsList({ ...t, done: true }, { project: 'p1', done: false })).toBe(false)
    expect(fitsList({ ...t, due: at(1, 9) }, { view: 'overdue' })).toBe(true)
    expect(fitsList({ ...t, done: true, due: at(1, 9) }, { view: 'overdue' })).toBe(false)
    expect(fitsList({ ...t, due: at(6, 9) }, { due_after: at(6, 0), due_before: at(7, 0) })).toBe(true)
    expect(fitsList({ ...t, due: at(7, 0) }, { due_after: at(6, 0), due_before: at(7, 0) })).toBe(false)
  })
  it('settles a changed task into cached pages: leaves, joins in order, never past the loaded range', () => {
    const qc = new QueryClient()
    const mk = (id: string, position: number, done = false) =>
      ({
        id,
        title: id,
        description: '',
        project_id: 'p1',
        parent_id: null,
        bucket_id: null,
        due: null,
        done,
        done_at: done ? at(5, 9) : null,
        favorite: false,
        labels: [],
        priority: 10,
        assignees: [],
        position,
        created_at: at(1, 9),
        updated_at: at(1, 9),
      }) as unknown as Task
    const cursor = (t: Task) => btoa(JSON.stringify(['position', [t.position, t.created_at, t.id]])).replace(/=+$/, '')
    const openKey = ['tasks', 'list', { project: 'p1', done: false, sort: 'position' }, 'pages']
    const doneKey = ['tasks', 'list', { project: 'p1', done: true, sort: 'done' }]
    const [a, b] = [mk('a', 1), mk('b', 3)]
    qc.setQueryData(openKey, { pages: [{ items: [a, b], total: 9, next: cursor(b) }], pageParams: [null] })
    qc.setQueryData(doneKey, { items: [], total: 0, next: null })
    settleTaskLists(qc, { tasks: [{ ...a, done: true, done_at: at(6, 9) }, mk('c', 2), mk('z', 99)] })
    expect(listItems(qc.getQueryData(openKey)).map((t) => t.id)).toEqual(['c', 'b']) // a left, c joined between, z waits for its page
    expect(listTotal(qc.getQueryData(openKey))).toBe(9)
    expect(listItems(qc.getQueryData(doneKey)).map((t) => t.id)).toEqual(['a'])
    settleTaskLists(qc, { gone: ['b'] })
    expect(listItems(qc.getQueryData(openKey)).map((t) => t.id)).toEqual(['c'])
  })
  it('finds the days a calendar still needs, and drop positions between neighbours', () => {
    expect(rangeGaps([[10, 20]], 0, 30)).toEqual([
      [0, 10],
      [20, 30],
    ])
    expect(
      rangeGaps(
        [
          [0, 15],
          [15, 40],
        ],
        10,
        30,
      ),
    ).toEqual([])
    expect(positionsBetween(2, 1, 2)).toEqual([1 + 1 / 3, 1 + 2 / 3])
    expect(positionsBetween(1, 5)).toEqual([6])
  })
  it('nests loaded subtasks, keeps orphans as roots', () => {
    const { roots, kids } = nestTasks([
      { id: 'a', parent_id: null },
      { id: 'b', parent_id: 'a' },
      { id: 'c', parent_id: 'zz' },
    ])
    expect(roots.map((t) => t.id)).toEqual(['a', 'c'])
    expect(kids.get('a')!.map((t) => t.id)).toEqual(['b'])
  })
  it('reschedules keeping the time and the start offset; month window starts on the first day of the week', () => {
    const r = rescheduleTo({ due: at(6, 17), start: at(5, 9) }, new Date(2026, 10, 10))!
    expect([new Date(r.due).getDate(), new Date(r.due).getHours(), new Date(r.start!).getDate()]).toEqual([10, 17, 9])
    expect(calendarRange(new Date(2026, 10, 1), 1).start.getDay()).toBe(1)
    expect(calendarRange(new Date(2026, 10, 1), 0).start.getDate()).toBe(1) // Nov 1 2026 is a Sunday
  })
  it('drops projects in the tree, never into their own subtree', () => {
    const p = (id: string, parent: string | null, position: number) =>
      ({ id, parent_id: parent, position, name: id, is_inbox: false, archived: false, favorite: false }) as Project
    const list = [p('a', null, 1), p('b', null, 2), p('c', 'a', 1)]
    expect(treeDrop(list, list[0], list[2], 'inside', false)).toBeNull()
    expect(treeDrop(list, list[1], list[0], 'inside', false)).toEqual({ parent_id: 'a', position: 2 })
    expect(treeDrop(list, list[2], list[0], 'before', false)).toEqual({ parent_id: null, position: 0 })
  })
  it('adds filters on top of a saved view without dropping its own', () => {
    expect(withFilters({ label: '1', priority_min: 10 }, { label: '2', prio: 0, assignee: 'me' })).toEqual({
      label: '1,2',
      priority_min: 10,
      assignee: 'me',
    })
  })
  it('groups by priority level (highest first, empty levels dropped) and plans Upcoming by day', () => {
    const t = (id: string, priority: number, due: string | null = null) => ({ id, priority, due, parent_id: null }) as unknown as Task
    const rows = [t('a', 0), t('b', 17), t('c', 20), t('d', 15)]
    const byPrio = groupTasks({
      view: 'today',
      items: rows,
      roots: rows,
      grouping: 'priority',
      projectList: false,
      sort: 'due',
      projectLabel: String,
    })
    expect(byPrio.map((g) => [g.key, g.items.map((x) => x.id)])).toEqual([
      ['p20', ['c']],
      ['p15', ['b', 'd']],
      ['p0', ['a']],
    ])
    const now = new Date(2026, 10, 9, 12)
    const soon = [t('e', 0, at(11, 9)), t('w', 0, at(16, 9))] // a week today: the server's upcoming has it too
    const upcoming = groupTasks({
      view: 'upcoming',
      items: soon,
      roots: soon,
      grouping: 'auto',
      projectList: false,
      sort: 'due',
      projectLabel: String,
      now,
    })
    expect(upcoming.map((g) => g.key)).toEqual([
      'today',
      'tomorrow',
      'day:2026-11-11',
      'day:2026-11-12',
      'day:2026-11-13',
      'day:2026-11-14',
      'day:2026-11-15',
      'day:2026-11-16',
    ])
    expect(upcoming[2].items.map((x) => x.id)).toEqual(['e'])
    expect(upcoming[7].items.map((x) => x.id)).toEqual(['w'])
    expect(upcoming.every((g) => g.keep)).toBe(true)
  })
  it('applies a PATCH as the server returns it: usernames become the people already assigned', () => {
    const alex = { id: 'u1', username: 'alex', name: 'Alex' }
    const task = { id: 'a', title: 'x', assignees: [alex] } as unknown as Task
    expect(applyPatch(task, { assignees: ['alex', 'sam'], title: 'y' })).toMatchObject({
      title: 'y',
      assignees: [alex, { id: 'sam', username: 'sam', name: 'sam' }],
    })
  })
  it('picks this weekend: the coming Saturday, or today on a Saturday or Sunday', () => {
    const day = (d: number) => thisWeekend(new Date(2026, 10, d)).getDate() // 2026-11-09 is a Monday
    expect([day(9), day(13), day(14), day(15)]).toEqual([14, 14, 14, 15])
  })
})

describe('task query-string state', () => {
  it('parses with defaults and rejects junk', () => {
    expect(parseTaskState('')).toMatchObject({ view: 'today', project: null, layout: 'list', sort: 'due', task: null })
    expect(parseTaskState('?view=nope&task=../x&layout=board')).toMatchObject({ view: 'today', task: null, layout: 'list' })
    expect(parseTaskState(`?project=${U}&layout=board`)).toMatchObject({ view: null, project: U, layout: 'board', sort: 'position' })
  })

  it('round-trips and switches lists cleanly', () => {
    const s = parseTaskState(`?project=${U}&layout=board&q=rent&task=${U}`)
    expect(parseTaskState(serializeTaskState(s))).toEqual(s)
    const next = nextTaskState(s, { view: 'upcoming' })
    expect(serializeTaskState(next)).toBe(`?view=upcoming&task=${U}`)
    expect(serializeTaskState(nextTaskState(next, { view: 'today', task: null }))).toBe('')
  })
})

describe('quick add preview', () => {
  it('spots labels, project, priority, date and repeat', () => {
    expect(previewQuick('Pay rent tomorrow 5pm *bills +Home !3 every month')).toEqual({
      title: 'Pay rent',
      labels: ['bills'],
      project: 'Home',
      priority: 3,
      when: 'tomorrow 5pm',
      repeat: 'every month',
    })
    expect(previewQuick('Call mom').title).toBe('Call mom')
  })
})
