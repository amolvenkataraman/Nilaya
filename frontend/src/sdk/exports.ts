// SPDX-License-Identifier: MIT
// What apps offer each other. An app never imports another app's files: it asks for a piece by name,
//   const TaskDrawer = useExport('tasks', 'TaskDrawer')
// and gets nothing while that app is off, so the feature just isn't there (the integration that uses it is off too).
// AppExports is the contract: what each built-in app offers, typed, so the offering app's defineApp({ exports }) is
// checked against it and the asking app sees the same types. An app loaded later adds its own with a module
// augmentation (declare module '@nilaya/sdk' { interface AppExports { bookmarks: { … } } }).
//
// An app's exports are a module the signed-in shell loads before it renders (shell/registry.ts), so useExport answers
// at once; on the public pages (no shell) nothing is exported. Values are plain: a component (React.lazy for a big
// one, rendered under <Suspense>), a function or a hook. A hook is the same one for the page's whole life (apps don't
// switch on or off without a reload), so
//   const search = (useExport('contacts', 'usePeopleSearch') ?? noPeople)(q)
// always calls the same number of hooks.
import type { ComponentType } from 'react'
import type { ContactBrief, Photo, Task, TaskPage } from '../lib/types'
import type { HeatPoint } from '../lib/map/points'
import type { Box } from '../lib/map/geo'

/** Filters for the photo heat map (Photos › Map and the Places heat layer), sent to GET /photos/points. */
export interface HeatFilter {
  year: string
  upTo: boolean
  library: string
  maxAlt: string
  planes: boolean
}
/** Query params of a task list (GET /tasks/). */
export type TaskQuery = Record<string, string | number | boolean | undefined>

export interface AppExports {
  tasks: {
    /** The task drawer (lazy: render under <Suspense>). */
    TaskDrawer: ComponentType<{ id: string | null; onClose: () => void; onOpen: (id: string) => void }>
    /** The round done check. */
    TaskCheck: ComponentType<{ task: Task; onToggle: () => void; size?: 'lg' }>
    useTasks(params: TaskQuery, enabled?: boolean): { data?: TaskPage; isFetching: boolean }
    useSetDone(): { mutate(v: { task: Task; done: boolean }): void }
    /** Quick add in Tasks' own language ("Pay rent tomorrow 5pm !3"). */
    useQuickTask(): { mutate(text: string, opts?: { onSuccess?: (task: Task) => void }): void; isPending: boolean }
  }
  contacts: {
    /** Small name search, the one every app uses (relationships, calendar attendees, photo people). */
    usePeopleSearch(q: string): { data?: { items: ContactBrief[] }; isFetching: boolean }
    avatarSrc(p: { id: string; has_avatar: boolean }): string | null
  }
  photos: {
    /** A contact's latest photos, when the contact is linked to one of your people in Photos. */
    useContactPhotos(contactId: string, limit: number): { person?: { id: number; photos: number }; photos: Photo[] }
    /** The photo heat layer's points for the visible box (nothing while `on` is false), with its filters. */
    usePhotoHeat(on: boolean): {
      filter: HeatFilter
      setFilter: (p: Partial<HeatFilter>) => void
      box: Box | null
      setBox: (b: Box | null) => void
      points: HeatPoint[] | null
      total: number
      fetching: boolean
    }
    HeatFilterControls: ComponentType<{ f: HeatFilter; set: (p: Partial<HeatFilter>) => void; enabled?: boolean }>
    /** The heat gradient's legend swatch. */
    HeatRamp: ComponentType
    /** The photo timeline filtered to a map area. */
    photosInArea(north: number, south: number, east: number, west: number): string
  }
}

const loaded = new Map<string, Record<string, unknown>>()

/** The shell hands over each app's exports once loaded (shell/registry.ts); only apps that are on. */
export function provideExports(app: string, exports: object) {
  loaded.set(app, exports as Record<string, unknown>)
}

/** Another app's piece, or undefined while that app is off. */
export function useExport<A extends keyof AppExports, N extends keyof AppExports[A]>(app: A, name: N): AppExports[A][N] | undefined
export function useExport<T = unknown>(app: string, name: string): T | undefined
export function useExport(app: string, name: string): unknown {
  return loaded.get(app)?.[name]
}
