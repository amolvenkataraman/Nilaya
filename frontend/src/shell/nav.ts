// The menu: launcher grid, command palette's pages and the g-then-letter jumps. One entry per app or platform part
// that's on, as its manifest's [web] nav says (the page's list, lib/apps.ts), in their order; then Settings, the
// shell's own, and the staff-only entries.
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

/** Every entry, in menu order: the apps and platform parts that are on, then Settings (never off). */
export const APPS: AppDef[] = [...APPS_ON.filter((a) => a.nav).map((a) => entry(a as Parameters<typeof entry>[0])), SETTINGS]

/** The launcher's groups, in the order their first app comes ('' first: Home, ungrouped). */
export const GROUPS = [...new Set(['', ...APPS.map((a) => a.group ?? '')])]

/** Staff-only entries at the end of System. */
export const STAFF_APPS: AppDef[] = [
  { id: 'usage', to: '/settings/usage', label: 'Usage', icon: 'chart', hue: '#0f766e', group: 'System', staff: true },
  { id: 'admin', to: '/admin/', label: 'Admin', icon: 'wrench', hue: '#475569', group: 'System', staff: true, external: true },
]

/** The entries with a g-then-letter jump. */
export const NAV = APPS.filter((a) => a.key).map((a) => ({ to: a.to, label: a.label, icon: a.icon, key: a.key! }))
