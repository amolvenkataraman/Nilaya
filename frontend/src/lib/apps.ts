// Which apps and cross-app integrations are on (their manifests, server/apps/<id>/app.toml and nilaya/platform.toml;
// switched in nilaya.toml with `manage.py app`; docs/APPS.md).
// The server (nilaya/spa.py) writes what's off into index.html as <meta name="nilaya-off" content="photos calendar.photos">,
// so routes, navigation and cross-app features are decided once, before any request. No tag (everything on, or the Vite
// dev server's own index.html): everything is on.
//
// enabled() is the one check for every cross-app feature: enabled('photos') for an app, enabled('calendar.photos') for an
// integration, enabled('placewise') for a shared service. The server computes an integration as off when an app it
// needs is off, and a shared service as off when no app that uses it is on, so one lookup answers each.

export const APP_IDS = ['home', 'calendar', 'tasks', 'habits', 'contacts', 'photos', 'places', 'notifications'] as const
/** Mirrors the manifests' integrations (app-manifest.json, written by `make api-types`; apps.test.ts keeps them in step). */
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
export type Switch = AppId | IntegrationId | (typeof SHARED_IDS)[number]

/** What's off, from the page's meta tag. */
export function readOff(doc: Document | undefined = typeof document === 'undefined' ? undefined : document): ReadonlySet<string> {
  const content = doc?.querySelector('meta[name="nilaya-off"]')?.getAttribute('content') ?? ''
  return new Set(content.split(/\s+/).filter(Boolean))
}

const OFF = readOff()

/** Whether an app or integration is on. Fixed for the page's life: a server restart applies a change. */
export function enabled(id: Switch, off: ReadonlySet<string> = OFF): boolean {
  return !off.has(id)
}

/** The items (routes, menu entries, links) whose app or integration is on; untagged items always are. */
export function whereOn<T extends { app?: Switch }>(items: readonly T[], off: ReadonlySet<string> = OFF): T[] {
  return items.filter((i) => !i.app || enabled(i.app, off))
}
