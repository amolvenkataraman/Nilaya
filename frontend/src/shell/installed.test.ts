// The shell loading installed apps' modules (shell/installed.ts): a broken one is left out and the rest carry on.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { type AppEntry, EVERYTHING, type PageApps } from '../lib/apps'
import { whyNot } from './installed'

const installed = (id: string): AppEntry => ({
  id,
  name: id,
  routes: [id],
  nav: { label: id, icon: 'link', group: 'Media', hue: '#4f46e5', order: 75 },
  module: `/static/apps/${id}/index.js`,
})
const page = async () => ({ default: () => null })

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('installed apps', () => {
  it("check that a module's default export is the app's definition", () => {
    const app = installed('notes')
    expect(whyNot({ id: 'notes', routes: [{ path: '/notes/*', page }] }, app)).toBeNull()
    expect(whyNot(undefined, app)).toMatch("isn't a definition")
    expect(whyNot({ id: 'tasks' }, app)).toMatch('"tasks", not "notes"')
    expect(whyNot({ id: 'notes', home: {} }, app)).toMatch("home isn't a list")
    expect(whyNot({ id: 'notes', routes: [{ path: '/tasks', page }] }, app)).toMatch("isn't under its manifest's routes")
    expect(whyNot({ id: 'notes', routes: [{ path: '/notes', page, access: 'public' }] }, app)).toMatch("isn't a signed-in page")
    expect(whyNot({ id: 'notes', routes: [{ path: '/notes' }] }, app)).toMatch('without a path or page')
  })

  it("leave out the apps whose module doesn't load, and keep the shell going with the rest", async () => {
    // A page listing five installed apps: one that works, and four that don't, each its own way.
    const listed: PageApps = {
      ...EVERYTHING,
      apps: [...EVERYTHING.apps, ...['notes', 'gone', 'throws', 'wrong', 'unstyled'].map(installed)],
    }
    listed.apps.at(-1)!.style = '/static/apps/unstyled/index.css'
    // The page's JSON block, read when lib/apps.ts runs: fresh copies of it and of the shell's modules.
    vi.resetModules()
    vi.stubGlobal('document', {
      getElementById: (id: string) => (id === 'nilaya-apps' ? { textContent: JSON.stringify(listed) } : null),
    })
    const { loadInstalled } = await import('./installed')
    const registry = await import('./registry')
    const { menu } = await import('./nav')
    const { enabled } = await import('../lib/apps')
    expect(menu().apps.map((a) => a.id)).toContain('gone') // as AppPage may see it while modules load

    const error = vi.spyOn(console, 'error').mockImplementation(() => {})
    const notes = { id: 'notes', routes: [{ path: '/notes', page }], palette: { actions: [{ id: 'n', label: 'New note', icon: 'plus' }] } }
    await loadInstalled({
      module: async (url) => {
        if (url.includes('/gone/')) throw new TypeError('Failed to fetch dynamically imported module')
        if (url.includes('/throws/')) throw new SyntaxError("The requested module '@nilaya/sdk' does not provide an export named 'nope'")
        return { default: url.includes('/wrong/') ? { id: 'someone-else' } : { ...notes, id: url.split('/')[3] } }
      },
      style: async (url) => {
        throw new Error(`${url} didn't load`)
      },
    })

    expect(registry.APPS.map((d) => d.id)).toContain('notes')
    expect(registry.ROUTES.filter((r) => r.app === 'notes').map((r) => r.path)).toEqual(['/notes'])
    expect(registry.PALETTE_ACTIONS.map((a) => a.label)).toContain('New note')
    const menuIds = menu().apps.map((a) => a.id)
    expect(menuIds).toContain('notes')
    for (const id of ['gone', 'throws', 'wrong', 'unstyled']) {
      expect(registry.APPS.map((d) => d.id)).not.toContain(id)
      expect(menuIds).not.toContain(id)
      expect(enabled(id as never)).toBe(false)
    }
    // The built-in apps are all still there, and each broken app said why.
    expect(registry.ROUTES.some((r) => r.app === 'tasks')).toBe(true)
    expect(error).toHaveBeenCalledTimes(4)
  })
})
