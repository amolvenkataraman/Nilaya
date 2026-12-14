import { describe, expect, it } from 'vitest'
import { BUILTIN } from '../apps/builtin'
import manifest from '../lib/app-manifest.json'
import { APPS, CREATE, HOME_CARDS, ROUTES } from './registry'
import { APPS as NAV_APPS } from './nav'
import { PARTS } from './parts'

const apps = manifest.apps as Record<string, { routes: string[]; nav: { order: number; label: string } | null }>

describe('the registry', () => {
  it('has a definition for each app and platform part in the manifests, and only those', () => {
    expect([...BUILTIN, ...PARTS].map((d) => d.id).sort()).toEqual(Object.keys(apps).sort())
  })

  it('lists the apps in menu order (everything is on in tests)', () => {
    const byOrder = Object.entries(apps).sort(([, a], [, b]) => (a.nav?.order ?? 1000) - (b.nav?.order ?? 1000))
    expect(APPS.map((d) => d.id)).toEqual(byOrder.map(([id]) => id))
    expect(NAV_APPS.map((a) => a.id)).toEqual([...byOrder.filter(([, a]) => a.nav).map(([id]) => id), 'settings'])
  })

  it("routes each app only under its manifest's paths (what nilaya/spa.py serves and 404s)", () => {
    for (const r of ROUTES) {
      const first = r.path.split('/')[1]
      if (first) expect(apps[r.app].routes, `${r.app}: ${r.path}`).toContain(first)
    }
    // Every manifest path has a page.
    for (const [id, a] of Object.entries(apps))
      for (const seg of a.routes)
        expect(
          ROUTES.some((r) => r.app === id && r.path.split('/')[1] === seg),
          `${id}: /${seg}`,
        ).toBe(true)
  })

  it('lists create dialogs first, and Home in its areas order', () => {
    expect(CREATE.map((c) => c.id)).toEqual(['task', 'event'])
    expect(HOME_CARDS.map((c) => c.id)).toEqual(['agenda', 'tasks', 'week', 'habits', 'inbox', 'links'])
  })
})
