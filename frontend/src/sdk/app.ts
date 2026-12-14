// SPDX-License-Identifier: MIT
// What an app hands the shell: defineApp({ id, routes, palette, home, … }) in apps/<id>/app.ts. The shell builds its
// routes, command palette, Home, Settings, shortcuts, reminders and feeds from these (shell/registry.ts) for the apps
// that are on; the app's menu entry (label, icon, colour, launcher group, g-key) comes from its manifest
// (server/apps/<id>/app.toml [web] nav), not from here.
//
// Everything is data, or a loader (`() => import('./Page')`) the shell calls when the piece is first needed, so an
// app's pages stay in their own chunks and the definitions stay small (they're in the first download). The palette
// search and `exports` are loaded with the signed-in shell, before it renders, so they're plain values from then on. The shape suits an app built as an ES module and loaded at run time too: one
// default export, the definition, importing only '@nilaya/sdk', '@nilaya/sdk/ui', '@nilaya/sdk/charts' and
// '@nilaya/sdk/map'.
import type { QueryClient } from '@tanstack/react-query'
import type { ComponentType } from 'react'
import type { IconName } from '../components/Icon'
import type { SwitchId } from '../lib/apps'
import type { AppExports } from './exports'

/** A module loaded when first needed (its own chunk), its piece the default export: `() => import('./CalendarPage')`. */
export type Load<T> = () => Promise<{ default: T }>

export interface AppRoute {
  /** As React Router writes it, from the site root: '/calendar/*', '/shared/albums/:id'. */
  path: string
  page: Load<ComponentType>
  /** Who may open it: 'app' (the default) signed in, in the shell; 'public' anyone, without the shell (nilaya/spa.py
   *  lets signed-out visitors load it); 'signed-out' only while signed out (signed in, the app's own route answers). */
  access?: 'app' | 'public' | 'signed-out'
  /** Starts the page's first requests while its code downloads (the same query keys as its hooks). */
  prefetch?: (qc: QueryClient) => void
}

/** One row of the command palette: a page, an action, a project, a search result. */
export interface PaletteEntry {
  id: string
  label: string
  icon: IconName
  /** Its heading in the list ('Actions' when not given). */
  group?: string
  /** Right-aligned: a count, a key, a due date. */
  hint?: string
  /** A dot of this colour instead of the icon. */
  colour?: string
  /** Where it goes, or what it does. */
  to?: string
  run?: () => void
}
/** What an app finds for the palette. `entries` are ranked by name with the pages and actions; `found` (results the
 *  app looked up, such as a server search) follow them while searching. */
export interface PaletteResults {
  entries?: PaletteEntry[]
  found?: PaletteEntry[]
  /** A lookup is running (the palette shows a spinner). */
  busy?: boolean
}
/** A hook the palette calls on every render while it's open: `q` as typed (trimmed), `settled` the same after typing
 *  stops. Called for every app that registers one, always in the same order. An entry with `run` closes the palette
 *  first. */
export type PaletteSearch = (q: string, settled: string) => PaletteResults

/** A card on Home. */
export interface HomeCard {
  /** Also its place in Home's grid: agenda, tasks, week, habits, inbox and links have named areas; any other card
   *  (or any missing one) makes the grid flow in equal columns. */
  id: string
  /** For "Couldn't load …". */
  label: string
  /** The integration it needs (home.calendar…): off, the card isn't there and fetches nothing. */
  when?: SwitchId
  /** The card (default export). `useSummary`, if the module has one, adds phrases to Home's line under the greeting
   *  ("2 tasks due"); both are loaded with Home's code, before it renders. */
  card: () => Promise<{ default: ComponentType; useSummary?: (now: Date) => string[] }>
  /** Mount only near the viewport, with this skeleton until then (cards below the fold). */
  lazy?: { title: string; rows: number }
  /** In the flowing grid: across the whole width. */
  size?: 'wide'
  /** Starts the card's requests while Home's code downloads. */
  prefetch?: (qc: QueryClient) => void
}

/** Something new the app makes: a palette action, a button on Home, and its key anywhere ("q"). */
export interface CreateEntry {
  id: string
  /** In the palette: 'New task'. */
  label: string
  /** On Home's buttons: 'Task'. */
  short: string
  icon: IconName
  /** A key that opens it anywhere (not while typing or with something open). */
  key?: string
  /** A page that makes it, or a dialog the shell opens in place (entries with a dialog are listed first). */
  to?: string
  dialog?: Load<ComponentType<{ open: boolean; onClose: () => void }>>
}

/** A tile in Home's quick links: a page, or one of the app's create entries (by id). */
export interface QuickLink {
  label: string
  sub: string
  to?: string
  create?: string
}

export type ShortcutRow = [keys: string, label: string]
/** A titled group of keys in Settings › Keyboard shortcuts. Keys as in "g t", "j / k", "Ctrl K". */
export type ShortcutGroup = [title: string, rows: ShortcutRow[]]

/** A section of its own on the Settings page, in the sidebar's Apps group. */
export interface SettingsSection {
  /** Its anchor: /settings#<id>. */
  id: string
  title: string
  icon: IconName
  section: Load<ComponentType>
}

/** A row on Notifications › Reminders, bound to one field of the app's settings. */
export type ReminderRow = {
  label: string
  hint: string
  /** The integration it needs (calendar.reminders…). */
  when?: SwitchId
  /** The control's id, for its label. */
  id?: string
} & (
  | { kind: 'minutes'; field: string; presets: number[] }
  | { kind: 'time'; field: string; toggle: string; timeLabel: string; toggleLabel: string }
  | { kind: 'select'; field: string; options: [value: string, label: string][] }
  | { kind: 'switch'; field: string; toggleLabel: string }
)
/** The app's reminder settings: 'auto' (automatic reminders: events, deadlines, tasks) or 'app' (nudges such as
 *  habits and birthdays). Rows are shown by kind, lead times first, then in app order. */
export interface Reminders {
  section: 'auto' | 'app'
  /** Its settings endpoint (GET and PATCH): 'calendar/settings'. */
  settings: string
  rows: ReminderRow[]
}

/** A kind of private ICS feed (Settings › Calendar feeds). */
export interface FeedKind {
  kind: string
  /** In the New feed list: 'Calendar events'. */
  label: string
  /** A new feed's name: 'Calendar'. */
  name: string
  icon: IconName
}

export interface AppDefinition<Id extends string = string> {
  /** The same as its manifest's id. */
  id: Id
  routes?: AppRoute[]
  palette?: { actions?: PaletteEntry[]; search?: Load<PaletteSearch> }
  home?: HomeCard[]
  settings?: SettingsSection[]
  create?: CreateEntry[]
  links?: QuickLink[]
  shortcuts?: ShortcutGroup[]
  reminders?: Reminders
  feeds?: FeedKind[]
  /** What other apps may use (useExport), as a module: `() => import('./exports')`. The contract for the built-in
   *  apps is in sdk/exports.ts. */
  exports?: () => Promise<Id extends keyof AppExports ? AppExports[Id] : Record<string, unknown>>
}

/** An app's definition, checked (and its exports against their contract). */
export const defineApp = <Id extends string>(def: AppDefinition<Id>): AppDefinition<Id> => def
