import { describe, expect, it } from 'vitest'
import manifest from './app-manifest.json'
import { ALL_APPS, visibleApps } from '../components/nav'
import { APP_IDS, type AppId, enabled, INTEGRATION_IDS, readOff, SHARED_IDS, type Switch, whereOn } from './apps'

/** A document whose <meta name="nilaya-off"> says `content` (null: no tag). */
const page = (content: string | null) =>
  ({
    querySelector: (sel: string) => (content !== null && sel === 'meta[name="nilaya-off"]' ? { getAttribute: () => content } : null),
  }) as unknown as Document

describe('app switches', () => {
  it('mirror the manifests', () => {
    expect([...APP_IDS].sort()).toEqual(Object.keys(manifest.apps).sort())
    expect([...INTEGRATION_IDS].sort()).toEqual(Object.keys(manifest.integrations).sort())
    expect([...SHARED_IDS]).toEqual(Object.keys(manifest.shared))
  })

  it('show each app in the menu as its manifest says', () => {
    const byOrder = Object.entries(manifest.apps).sort(([, a], [, b]) => a.nav.order - b.nav.order)
    expect(byOrder.map(([id]) => id)).toEqual(ALL_APPS.filter((a) => a.id !== 'settings').map((a) => a.id))
    for (const [id, { nav, routes }] of byOrder) {
      const app = ALL_APPS.find((a) => a.id === id)!
      expect({ label: app.label, icon: app.icon, group: app.group, key: app.key, hue: app.hue }).toEqual({
        label: nav.label,
        icon: nav.icon,
        group: nav.group,
        key: nav.key,
        hue: nav.hue,
      })
      expect(app.to).toBe(`/${routes[0] ?? ''}`)
    }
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
