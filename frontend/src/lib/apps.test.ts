import { describe, expect, it } from 'vitest'
import registry from '../../../server/nilaya/app_registry.json'
import { ALL_APPS, visibleApps } from '../components/nav'
import { APP_IDS, type AppId, enabled, INTEGRATION_IDS, readOff, SHARED_IDS, type Switch, whereOn } from './apps'

/** A document whose <meta name="nilaya-off"> says `content` (null: no tag). */
const page = (content: string | null) =>
  ({
    querySelector: (sel: string) => (content !== null && sel === 'meta[name="nilaya-off"]' ? { getAttribute: () => content } : null),
  }) as unknown as Document

describe('app switches', () => {
  it('mirror the registry', () => {
    expect([...APP_IDS]).toEqual(Object.keys(registry.apps))
    expect([...INTEGRATION_IDS].sort()).toEqual(Object.keys(registry.integrations).sort())
    expect([...SHARED_IDS]).toEqual(Object.keys(registry.shared))
  })

  it('read what is off from the page', () => {
    expect(readOff(page(null)).size).toBe(0)
    expect(readOff(page('')).size).toBe(0)
    expect(readOff(undefined).size).toBe(0)
    expect([...readOff(page(' photos  calendar.photos\n'))]).toEqual(['photos', 'calendar.photos'])
  })

  it('answer enabled() for apps and integrations', () => {
    const off = readOff(page('photos calendar.photos'))
    expect(enabled('photos', off)).toBe(false)
    expect(enabled('calendar.photos', off)).toBe(false)
    expect(enabled('calendar', off)).toBe(true)
    expect(enabled('calendar.tasks', off)).toBe(true)
    // In tests there is no tag: everything is on.
    for (const id of [...APP_IDS, ...INTEGRATION_IDS]) expect(enabled(id)).toBe(true)
  })

  it('filter tagged items and keep untagged ones', () => {
    const items: { id: string; app?: Switch }[] = [
      { id: 'a', app: 'calendar' },
      { id: 'b', app: 'photos' },
      { id: 'c' },
      { id: 'd', app: 'places.photos' },
    ]
    const ids = (off: string) => whereOn(items, readOff(page(off))).map((i) => i.id)
    expect(ids('')).toEqual(['a', 'b', 'c', 'd'])
    expect(ids('photos places.photos')).toEqual(['a', 'c'])
    expect(ids('calendar photos places.photos')).toEqual(['c'])
  })

  it('leave apps that are off out of the navigation, never Settings', () => {
    const only = (app: AppId) => visibleApps(ALL_APPS, new Set(APP_IDS.filter((id) => id !== app))).map((a) => a.id)
    expect(only('calendar')).toEqual(['calendar', 'settings'])
    expect(only('photos')).toEqual(['photos', 'settings'])
    expect(visibleApps(ALL_APPS).map((a) => a.id)).toEqual(ALL_APPS.map((a) => a.id))
    // Every app has a launcher entry (and so a route to drop when it's off).
    for (const id of APP_IDS) expect(ALL_APPS.some((a) => a.id === id)).toBe(true)
  })
})
