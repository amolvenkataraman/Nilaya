import { describe, expect, it } from 'vitest'
import manifest from './app-manifest.json'
import { APP_IDS, EVERYTHING, enabled, INTEGRATION_IDS, onIds, type PageApps, readApps, SHARED_IDS, type SwitchId, whereOn } from './apps'

/** A document whose JSON block says `apps` (null: no block). */
const page = (apps: PageApps | string | null) =>
  ({
    getElementById: (id: string) =>
      apps !== null && id === 'nilaya-apps' ? { textContent: typeof apps === 'string' ? apps : JSON.stringify(apps) } : null,
  }) as unknown as Document

const only = (apps: string[], integrations: string[] = [], shared: string[] = []): PageApps => ({
  apps: EVERYTHING.apps.filter((a) => apps.includes(a.id)),
  integrations,
  shared,
})

describe('app switches', () => {
  it('mirror the manifests', () => {
    expect([...APP_IDS].sort()).toEqual(Object.keys(manifest.apps).sort())
    expect([...INTEGRATION_IDS].sort()).toEqual(Object.keys(manifest.integrations).sort())
    expect([...SHARED_IDS]).toEqual(Object.keys(manifest.shared))
  })

  it('read what is on from the page', () => {
    expect(readApps(page(null))).toBe(EVERYTHING)
    expect(readApps(undefined)).toBe(EVERYTHING)
    const some = only(['home', 'calendar'], ['home.calendar'])
    expect(readApps(page(some))).toEqual(some)
  })

  it('answer enabled() for apps, integrations and shared services', () => {
    const on = onIds(only(['home', 'calendar', 'tasks'], ['calendar.tasks'], []))
    expect(enabled('photos', on)).toBe(false)
    expect(enabled('calendar.photos', on)).toBe(false)
    expect(enabled('placewise', on)).toBe(false)
    expect(enabled('calendar', on)).toBe(true)
    expect(enabled('calendar.tasks', on)).toBe(true)
    // In tests there is no block: everything is on.
    for (const id of [...APP_IDS, ...INTEGRATION_IDS, ...SHARED_IDS]) expect(enabled(id)).toBe(true)
  })

  it('filter tagged items and keep untagged ones', () => {
    const items: { id: string; app?: SwitchId }[] = [
      { id: 'a', app: 'calendar' },
      { id: 'b', app: 'photos' },
      { id: 'c' },
      { id: 'd', app: 'places.photos' },
    ]
    const ids = (p: PageApps) => whereOn(items, onIds(p)).map((i) => i.id)
    expect(ids(EVERYTHING)).toEqual(['a', 'b', 'c', 'd'])
    expect(ids(only(['calendar', 'places']))).toEqual(['a', 'c'])
    expect(ids(only([]))).toEqual(['c'])
  })
})
