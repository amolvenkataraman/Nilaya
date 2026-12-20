// The menu: launcher grid, command palette's pages and the g-then-letter jumps. One entry per app or platform part
// that's on, as its manifest's [web] nav says (the page's list, lib/apps.ts), in their order; then Settings, the
// shell's own, and the staff-only entries.
//
// menu() rather than lists made when this module runs: it may run while installed apps' modules load (AppPage, in
// the SDK, imports it), before the shell drops one that didn't load (lib/apps.ts dropApp). The lists are made again
// only if that changed the apps, so they're the same objects on every render.
import { asIcon, type IconName } from '../components/Icon'
import { APPS_ON, type AppEntry } from '../lib/apps'

export interface AppDef {
  id: string
  to: string
  label: string
  icon: IconName
  key?: string
  hue: string
  external?: boolean
  group?: string
  staff?: boolean
}

const entry = (a: AppEntry & { nav: NonNullable<AppEntry['nav']> }): AppDef => ({
  id: a.id,
  to: `/${a.routes[0] ?? ''}`,
  label: a.nav.label,
  icon: asIcon(a.nav.icon, 'apps'),
  key: a.nav.key,
  hue: a.nav.hue,
  group: a.nav.group,
})

export const SETTINGS: AppDef = {
  id: 'settings',
  to: '/settings',
  label: 'Settings',
  icon: 'settings',
  key: 's',
  hue: '#64748b',
  group: 'System',
}

export interface Menu {
  /** Every entry, in menu order: the apps and platform parts that are on, then Settings (never off). */
  apps: AppDef[]
  /** The launcher's groups, in the order their first app comes ('' first: Home, ungrouped). */
  groups: string[]
  /** The entries with a g-then-letter jump. */
  keys: { to: string; label: string; icon: IconName; key: string }[]
}

let made: { count: number; menu: Menu } | null = null

/** The menu, for the apps that are on. */
export function menu(): Menu {
  if (made?.count === APPS_ON.length) return made.menu
  const apps = [...APPS_ON.filter((a) => a.nav).map((a) => entry(a as Parameters<typeof entry>[0])), SETTINGS]
  const groups = [...new Set(['', ...apps.map((a) => a.group ?? '')])]
  const keys = apps.filter((a) => a.key).map((a) => ({ to: a.to, label: a.label, icon: a.icon, key: a.key! }))
  made = { count: APPS_ON.length, menu: { apps, groups, keys } }
  return made.menu
}

/** Staff-only entries at the end of System. */
export const STAFF_APPS: AppDef[] = [
  { id: 'usage', to: '/settings/usage', label: 'Usage', icon: 'chart', hue: '#0f766e', group: 'System', staff: true },
  { id: 'admin', to: '/admin/', label: 'Admin', icon: 'wrench', hue: '#475569', group: 'System', staff: true, external: true },
]
