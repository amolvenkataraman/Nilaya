// The apps that are on, and everything the shell builds from them: routes, the palette's actions and searches, Home's
// cards and quick links, create entries ("New task", its "q"), keyboard shortcuts, reminder settings and feed kinds.
// The definitions are the built-in apps' app.ts (apps/builtin.ts), the shell's own parts (parts.ts) and the installed
// apps' modules (shell/installed.ts, addApps); which of them are on, and in what order, is the page's list
// (lib/apps.ts, from the manifests). An app that's off contributes nothing and none of its code is downloaded beyond
// its definition.
//
// Lists are in menu order (the manifests' nav order) unless a comment says otherwise. They're live bindings, made
// again once when the installed apps arrive (addApps), before anything reads them: the router is built after that
// (main.tsx), and the modules that keep a list of their own (Shell, Home, Settings) load after it.
import type { QueryClient } from '@tanstack/react-query'
import type { ComponentType } from 'react'
import { BUILTIN } from '../apps/builtin'
import { APPS_ON, enabled } from '../lib/apps'
import type {
  AppDefinition,
  AppRoute,
  CreateEntry,
  FeedKind,
  HomeCard,
  PaletteEntry,
  PaletteSearch,
  QuickLink,
  ReminderRow,
  Reminders,
  SettingsSection,
  ShortcutGroup,
} from '../sdk/app'
import { provideExports } from '../sdk/exports'
import { PARTS } from './parts'

type Tagged<T> = T & { app: string }

/** The definitions of the apps and platform parts that are on, in menu order. */
export let APPS: readonly AppDefinition[] = []
export let ROUTES: Tagged<AppRoute>[] = []
/** Dialogs first (they open in place: "New task" before "New event" on Home and in the palette). */
export let CREATE: Tagged<CreateEntry>[] = []
export let PALETTE_ACTIONS: Tagged<PaletteEntry>[] = []
/** Home's cards whose integration is on, in AREAS order, any other app's after them. */
export let HOME_CARDS: Tagged<HomeCard>[] = []
export let LINKS: Tagged<QuickLink>[] = []
export let SHORTCUTS: ShortcutGroup[] = []
export let FEEDS: FeedKind[] = []
export let SETTINGS: Tagged<SettingsSection>[] = []
/** Each app's reminder settings with only the rows whose integration is on; apps with none left out. */
export let REMINDERS: (Reminders & { app: string; name: string })[] = []

/** Home's named grid areas (shell/home/grid.tsx), in the order the cards come in the page (and so for the keyboard and
 *  screen readers). */
export const AREAS = ['agenda', 'tasks', 'week', 'habits', 'inbox', 'links'] as const

let definitions: readonly AppDefinition[] = [...PARTS, ...BUILTIN]

/** Works out every list from the definitions of the apps that are on (APPS_ON: which, and their order). */
function build() {
  const order = new Map(APPS_ON.map((a, i) => [a.id, i]))
  APPS = definitions.filter((d) => order.has(d.id)).sort((a, b) => order.get(a.id)! - order.get(b.id)!)
  const each = <T>(pick: (d: AppDefinition) => readonly T[] | undefined): Tagged<T>[] =>
    APPS.flatMap((d) => (pick(d) ?? []).map((x) => ({ ...x, app: d.id })))
  ROUTES = each((d) => d.routes)
  CREATE = each((d) => d.create).sort((a, b) => Number(!a.dialog) - Number(!b.dialog))
  PALETTE_ACTIONS = each((d) => d.palette?.actions)
  HOME_CARDS = each((d) => d.home)
    .filter((c) => !c.when || enabled(c.when))
    .map((c, i) => ({ c, i, area: (AREAS as readonly string[]).indexOf(c.id) }))
    .sort((a, b) => (a.area < 0 ? 99 : a.area) - (b.area < 0 ? 99 : b.area) || a.i - b.i)
    .map((x) => x.c)
  LINKS = each((d) => d.links)
  SHORTCUTS = APPS.flatMap((d) => d.shortcuts ?? [])
  FEEDS = APPS.flatMap((d) => d.feeds ?? [])
  SETTINGS = each((d) => d.settings)
  REMINDERS = APPS.flatMap((d) => {
    const rows = (d.reminders?.rows ?? []).filter((r: ReminderRow) => !r.when || enabled(r.when))
    const name = APPS_ON.find((a) => a.id === d.id)?.name ?? d.id
    return d.reminders && rows.length ? [{ ...d.reminders, rows, app: d.id, name }] : []
  })
}
build()

/** Adds the installed apps' definitions (shell/installed.ts), once their modules have loaded: before the router is
 *  built and anything renders, so every list above includes them from the start. */
export function addApps(installed: readonly AppDefinition[]) {
  definitions = [...definitions, ...installed]
  build()
}

/** Starts Home's requests while its code downloads (the cards' own query factories, so the same cache entries). */
export function prefetchHome(qc: QueryClient) {
  for (const c of HOME_CARDS) c.prefetch?.(qc)
}

/** The palette's searches, once loaded (loadShell), in menu order. */
export let SEARCHES: readonly PaletteSearch[] = []
/** The create entries' dialogs, by entry id, once loaded (loadShell). */
export const DIALOGS = new Map<string, ComponentType<{ open: boolean; onClose: () => void }>>()

let loading: Promise<void> | null = null
/** What the signed-in shell needs before it renders: each app's exports (useExport answers at once from then on),
 *  palette search and create dialogs (a key opens one at once). Loaded with the shell's own code, in parallel. */
export function loadShell(): Promise<void> {
  loading ??= Promise.all([
    ...APPS.map(async (d) => {
      if (d.exports) provideExports(d.id, await d.exports())
    }),
    Promise.all(APPS.map((d) => d.palette?.search?.().then((m) => m.default))).then((s) => {
      SEARCHES = s.filter((x): x is PaletteSearch => !!x)
    }),
    ...CREATE.map(async (c) => {
      if (c.dialog) DIALOGS.set(c.id, (await c.dialog()).default)
    }),
  ]).then(() => {})
  return loading
}
