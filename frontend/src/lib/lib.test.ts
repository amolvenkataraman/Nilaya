import { dayHeading, dayLabel } from './dates'
import { fmtFileSize, fmtHours } from './format'
import { describe, expect, it, vi, afterEach } from 'vitest'
import { api, apiUrl, ApiError, errorMessage, readCookie, safeHref, appRoute } from './api'
import { groupByDue, groupByDay, monthGrid, dueLabel } from './dates'
import { fmtDate, fmtHour, fmtLongDate, fmtNumericDay, fmtStamp, fmtTime } from './dates'
import { DEFAULT_DISPLAY, type DisplayPrefs, setDisplayPrefs } from './display'
import { fmtAltitude, fmtDistance } from './map/geo'
import { parseTaskState, serializeTaskState, nextTaskState } from './qs'
import { justify } from './justify'
import { previewQuick } from './quick'
import { contrast, readable, SURFACE } from './colour'
import { readPref, writePref } from './storage'

const U = '462e4def-457f-4e97-9482-7eeaa1fdfd71'

describe('api client', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('builds URLs, skipping empty params, and refuses absolute URLs', () => {
    expect(apiUrl('tasks/', { view: 'today', q: '', project: null, limit: 5 })).toBe('/api/v3/tasks/?view=today&limit=5')
    expect(() => apiUrl('https://evil.example/x')).toThrow()
    expect(() => apiUrl('//evil.example/x')).toThrow()
  })

  it('reads the csrftoken cookie', () => {
    expect(readCookie('csrftoken', 'a=1; csrftoken=abc%3D; b=2')).toBe('abc=')
    expect(readCookie('csrftoken', 'xcsrftoken=no')).toBe('')
  })

  it('sends CSRF + JSON on unsafe methods and surfaces API errors', async () => {
    vi.stubGlobal('document', { cookie: 'csrftoken=tok' })
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: 'Nope' }), { status: 400 }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(api('tasks/', { method: 'POST', body: { title: 'x' } })).rejects.toEqual(new ApiError(400, 'Nope', { detail: 'Nope' }))
    const [, init] = fetchMock.mock.calls[0]
    expect(init.headers['X-CSRFToken']).toBe('tok')
    expect(init.headers['Content-Type']).toBe('application/json')
    expect(init.credentials).toBe('same-origin')
    expect(init.body).toBe('{"title":"x"}')
    // Uploads: FormData goes as is, with CSRF and the browser's own multipart Content-Type.
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }))
    const form = new FormData()
    await api('contacts/import/preview', { method: 'POST', body: form })
    const [, up] = fetchMock.mock.calls[1]
    expect(up.body).toBe(form)
    expect(up.headers['Content-Type']).toBeUndefined()
    expect(up.headers['X-CSRFToken']).toBe('tok')
  })

  it('redirects to login on 401', async () => {
    const assign = vi.fn()
    vi.stubGlobal('window', { location: { pathname: '/tasks', search: '?view=done', assign } })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 401 })))
    await expect(api('me')).rejects.toBeInstanceOf(ApiError)
    expect(assign).toHaveBeenCalledWith('/login?next=%2Ftasks%3Fview%3Ddone')
  })

  it('formats validation errors', () => {
    expect(errorMessage(422, { detail: [{ loc: ['body', 'payload', 'name'], msg: 'Field required' }] })).toBe('name: Field required')
  })

  it('only links same-site paths and http(s) URLs', () => {
    expect(safeHref('/tasks/?task=1')).toBe('/tasks/?task=1')
    expect(safeHref('https://example.com/a')).toBe('https://example.com/a')
    expect(safeHref('javascript:alert(1)')).toBeNull()
    expect(safeHref('//evil.example')).toBeNull()
    expect(safeHref('/\\evil.example')).toBeNull()
    expect(safeHref('/\t/evil.example')).toBeNull() // browsers drop the tab: "//evil.example"
    expect(safeHref('/\n/evil.example')).toBeNull()
    expect(appRoute('/tasks/?task=abc')).toBe('/tasks/?task=abc') // the router ignores the trailing slash
    expect(appRoute('/contacts?person=1')).toBe('/contacts?person=1')
    for (const serverSide of [
      '/accounts/profile/',
      '/app/tasks',
      '/map/',
      '/photos/?album=x',
      '/api/v3/me',
      '//evil.example',
      'https://example.com/',
    ])
      expect(appRoute(serverSide)).toBeNull()
  })
})

describe('dates', () => {
  const now = new Date(2026, 10, 4, 15, 0) // Wed Nov 4 2026, 3 PM local

  it('groups tasks by due date', () => {
    const items = [
      { id: 'a', due: new Date(2026, 10, 3, 9).toISOString() }, // yesterday -> overdue
      { id: 'b', due: new Date(2026, 10, 4, 23, 59).toISOString() }, // today (date-only)
      { id: 'c', due: new Date(2026, 10, 4, 9).toISOString() }, // earlier today -> overdue
      { id: 'd', due: new Date(2026, 10, 5, 10).toISOString() }, // tomorrow
      { id: 'e', due: new Date(2026, 10, 7, 10).toISOString() }, // Saturday
      { id: 'f', due: new Date(2026, 11, 1).toISOString() }, // later
      { id: 'g', due: null },
    ]
    const groups = groupByDue(items, (t) => t.due, now)
    expect(groups.map((g) => [g.key, g.items.map((t) => t.id).join('')])).toEqual([
      ['overdue', 'ac'],
      ['today', 'b'],
      ['tomorrow', 'd'],
      ['day:2026-11-07', 'e'],
      ['later', 'f'],
      ['nodate', 'g'],
    ])
    expect(groups[3].label).toMatch(/Sat/)
  })

  it('groups photos by day and builds Monday-first month grids', () => {
    const days = groupByDay([{ d: '2026-08-01T15:00:00' }, { d: '2026-08-01T09:00:00' }, { d: '2026-07-30T10:00:00' }], (x) => x.d)
    expect(days.map((g) => [g.key, g.items.length])).toEqual([
      ['2026-08-01', 2],
      ['2026-07-30', 1],
    ])
    const grid = monthGrid(new Date(2026, 10, 15), 1)
    expect(grid).toHaveLength(6)
    expect(grid[0][0].getDay()).toBe(1)
    expect(grid[0][6].getDate()).toBe(1) // Nov 1 2026 is a Sunday
  })

  it('labels due dates', () => {
    expect(dueLabel(new Date(2026, 10, 4, 23, 59).toISOString(), now)).toBe('Today')
    expect(dueLabel(new Date(2026, 10, 5, 23, 59).toISOString(), now)).toBe('Tomorrow')
  })
})

describe('display preferences', () => {
  const d = new Date(2026, 10, 24, 15, 5, 9) // Tue Nov 24 2026, 3:05:09 PM local
  const show = (p: Partial<DisplayPrefs>) => setDisplayPrefs({ ...DEFAULT_DISPLAY, ...p })
  // ICU puts a narrow no-break space before AM/PM.
  const text = (s: string) => s.replace(/\s/g, ' ')
  const browser12h = /\d [AP]M$/i.test(text(new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(d)))
  afterEach(() => setDisplayPrefs(DEFAULT_DISPLAY))

  it("follows the browser's locale until a format is chosen", () => {
    expect(fmtStamp(d)).toBe(d.toLocaleString())
    expect(fmtTime(d)).toBe(d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }))
  })

  it('shows the chosen clock, and keeps the browser clock when only the date format changes', () => {
    const at = (h: number) => new Date(2026, 0, 1, h)
    show({ time_format: '12h', date_format: 'mdy' }) // en-US's "PM", whatever the test machine's locale
    expect([fmtTime(d), fmtHour(at(15))].map(text)).toEqual(['3:05 PM', '3 PM'])
    show({ time_format: '24h' })
    expect([fmtTime(d), fmtHour(at(15)), fmtHour(at(9))]).toEqual(['15:05', '15:00', '09:00'])
    show({ date_format: 'dmy' })
    expect(/\d [ap]m$/i.test(text(fmtTime(d)))).toBe(browser12h)
  })

  it('orders dates as chosen, relative labels unchanged', () => {
    show({ date_format: 'mdy' })
    expect([fmtNumericDay(d), fmtDate(d), fmtLongDate(d)]).toEqual(['11/24/2026', 'Nov 24', 'Tuesday, November 24'])
    show({ date_format: 'dmy' })
    expect([fmtNumericDay(d), fmtDate(d), fmtDate(d, { month: 'short', day: 'numeric', year: 'numeric' })]).toEqual([
      '24/11/2026',
      '24 Nov',
      '24 Nov 2026',
    ])
    show({ date_format: 'ymd', time_format: '24h' })
    expect([
      fmtNumericDay(d),
      fmtStamp(d),
      fmtDate(d),
      fmtDate(d, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }),
      fmtDate(d, { month: 'long', year: 'numeric' }),
      dueLabel(new Date(2026, 10, 24, 17).toISOString(), d),
    ]).toEqual(['2026-11-24', '2026-11-24, 15:05:09', 'Nov 24', 'Tue, 2026 Nov 24', '2026 November', 'Today 17:00'])
  })

  it('prints distances and altitudes in the chosen units', () => {
    show({ units: 'km' })
    expect([fmtDistance(12_345, 'precise'), fmtDistance(350), fmtAltitude(350)]).toEqual(['12.35 km', '350 m', '350 m'])
    show({ units: 'mi' })
    expect([fmtDistance(100), fmtDistance(12_345), fmtDistance(12_345, 'precise'), fmtAltitude(100)]).toEqual([
      '328 ft',
      '7.7 mi',
      '7.67 mi',
      '328 ft',
    ])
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

describe('contrast-aware colours', () => {
  it('keeps colours that stand out and fixes ones that do not', () => {
    expect(readable('#3b82f6', SURFACE.light)).toBe('#3b82f6')
    const pale = readable('#ffff99', SURFACE.light)
    expect(contrast(pale, SURFACE.light)).toBeGreaterThanOrEqual(3)
    const dim = readable('#1a1a40', SURFACE.dark)
    expect(contrast(dim, SURFACE.dark)).toBeGreaterThanOrEqual(3)
    expect(readable('nope', SURFACE.light)).toBe('#64748b')
  })
})

describe('favicon', () => {
  it('serialises an app glyph onto its colour tile, once per app', async () => {
    const { faviconSvg, faviconUrl } = await import('./favicon')
    const svg = faviconSvg('calendar', '#0891b2')
    expect(svg).toMatch(
      /^<svg xmlns="http:\/\/www.w3.org\/2000\/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8.5" fill="#0891b2"\/>/,
    )
    expect(svg).toContain('<rect x="3" y="4.5" width="18" height="16.5" rx="2.5"></rect><path d="M3 9.5h18M8 3v3M16 3v3"></path>')
    expect(faviconSvg('apps', '#000')).toContain('fill="currentColor" stroke="none"')
    expect(faviconUrl('calendar', '#0891b2')).toBe('data:image/svg+xml,' + encodeURIComponent(svg))
  })
})

describe('device preferences', () => {
  afterEach(() => vi.unstubAllGlobals())
  it('keep the stored formats and fall back when storage is broken', () => {
    const store = new Map<string, string>([
      ['flag', '1'],
      ['set', '["a","b"]'],
      ['bad', '{oops'],
    ])
    vi.stubGlobal('localStorage', { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v) })
    expect(readPref('flag', false)).toBe(true)
    expect([...readPref('set', new Set<string>())]).toEqual(['a', 'b'])
    expect(readPref('bad', { x: 1 })).toEqual({ x: 1 })
    writePref('flag', false)
    writePref('set', new Set(['c']))
    expect([store.get('flag'), store.get('set')]).toEqual(['0', '["c"]'])
    vi.stubGlobal('localStorage', {
      getItem: () => {
        throw new Error('blocked')
      },
    })
    expect(readPref('flag', true)).toBe(true)
  })
})

describe('one format for durations, sizes and day headings', () => {
  it('says hours the same way everywhere', () => {
    expect([0, 0.75, 0.8, 9.84, 12.4].map(fmtHours)).toEqual(['0 h', '45 min', '48 min', '9.8 h', '12 h'])
  })
  it('sizes files from bytes', () => {
    expect([512, 40 * 1024, 1.5 * 1024 * 1024].map(fmtFileSize)).toEqual(['512 bytes', '40 KB', '1.5 MB'])
  })
  it('heads upcoming and past days', () => {
    const now = new Date(2026, 10, 3, 12)
    expect(dayHeading(new Date(2026, 10, 4), now)).toMatch(/^Tomorrow · /)
    expect(dayLabel(new Date(2026, 10, 2), now)).toBe('Yesterday')
  })
})
