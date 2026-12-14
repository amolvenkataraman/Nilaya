// Which apps, cross-app integrations and shared services are on (their manifests, server/apps/<id>/app.toml and
// nilaya/platform.toml; switched in nilaya.toml with `manage.py app`; docs/APPS.md).
// The server (nilaya/spa.py) writes what's on into index.html as a JSON block, <script type="application/json"
// id="nilaya-apps">: each app that's on with its name, page routes and menu entry (an installed app also with its
// module's URL), then the integrations and shared services that are on. JSON is data, not a script, so the strict CSP stays as it is. Routes, navigation and
// cross-app features are decided once from it, before any request. No block (the Vite dev server's own index.html):
// everything in the manifests (app-manifest.json, written by `make api-types`) is on.
//
// enabled() is the one check for every cross-app feature: enabled('photos') for an app, enabled('calendar.photos') for an
// integration, enabled('placewise') for a shared service. The server computes an integration as off when an app it
// needs is off, and a shared service as off when no app that uses it is on, so one lookup answers each.
import manifest from './app-manifest.json'

export const APP_IDS = ['home', 'calendar', 'tasks', 'habits', 'contacts', 'photos', 'places', 'notifications'] as const
/** Mirrors the manifests' integrations (app-manifest.json; apps.test.ts keeps them in step). */
export const INTEGRATION_IDS = [
  'calendar.tasks',
  'calendar.photos',
  'calendar.contacts',
  'calendar.places',
  'places.photos',
  'photos.contacts',
  'calendar.reminders',
  'tasks.reminders',
  'habits.reminders',
  'contacts.reminders',
  'home.calendar',
  'home.tasks',
  'home.habits',
  'home.notifications',
] as const
/** Mirrors "shared": services on while any app that uses them is on (placewise: Places or Photos). */
export const SHARED_IDS = ['placewise'] as const
export type AppId = (typeof APP_IDS)[number]
export type IntegrationId = (typeof INTEGRATION_IDS)[number]
export type SwitchId = AppId | IntegrationId | (typeof SHARED_IDS)[number]

/** An app's menu entry, from its manifest's [web] nav. */
export interface NavEntry {
  label: string
  /** An icon name (components/Icon.tsx). */
  icon: string
  /** The launcher's group ('' for none). */
  group: string
  /** "g" then this letter jumps to the app. */
  key?: string
  hue: string
  order: number
}
/** An app or platform part that's on, as the page lists it. */
export interface AppEntry {
  id: string
  name: string
  /** The first segment of its page paths (the first is where its menu entry goes; none: `/`). */
  routes: string[]
  nav?: NavEntry | null
  core?: boolean
  /** An installed app's built ES module and stylesheet (/static/apps/<id>/…), loaded by the shell (shell/installed.ts). */
  module?: string
  style?: string
}
export interface PageApps {
  apps: AppEntry[]
  integrations: string[]
  shared: string[]
}

/** Everything in the manifests, all on. */
export const EVERYTHING: PageApps = {
  apps: Object.entries(manifest.apps).map(([id, a]) => ({ id, ...a })),
  integrations: Object.keys(manifest.integrations),
  shared: Object.keys(manifest.shared),
}

/** What's on, from the page's JSON block (everything, without one). */
export function readApps(doc: Document | undefined = typeof document === 'undefined' ? undefined : document): PageApps {
  const text = doc?.getElementById('nilaya-apps')?.textContent
  return text ? (JSON.parse(text) as PageApps) : EVERYTHING
}

const PAGE = readApps()
/** The ids that are on: apps, integrations and shared services. */
export const onIds = (page: PageApps): ReadonlySet<string> => new Set([...page.apps.map((a) => a.id), ...page.integrations, ...page.shared])
const ON = new Set(onIds(PAGE))
const SORTED = [...PAGE.apps].sort((a, b) => (a.nav?.order ?? 1000) - (b.nav?.order ?? 1000))

/** The apps and platform parts that are on, in menu order (their manifests' nav order). Fixed for the page's life
 *  once the shell has loaded the installed apps' modules (dropApp). */
export const APPS_ON: readonly AppEntry[] = SORTED

/** An installed app whose module didn't load is off for this page, with its integrations (shell/installed.ts, before
 *  anything renders from APPS_ON). */
export function dropApp(id: string) {
  const i = SORTED.findIndex((a) => a.id === id)
  if (i >= 0) SORTED.splice(i, 1)
  for (const on of [...ON]) if (on === id || on.startsWith(`${id}.`)) ON.delete(on)
}

/** Whether an app or integration is on. Fixed for the page's life: a server restart applies a change. */
export function enabled(id: SwitchId, on: ReadonlySet<string> = ON): boolean {
  return on.has(id)
}

/** The items (routes, menu entries, links) whose app or integration is on; untagged items always are. */
export function whereOn<T extends { app?: SwitchId }>(items: readonly T[], on: ReadonlySet<string> = ON): T[] {
  return items.filter((i) => !i.app || enabled(i.app, on))
}
