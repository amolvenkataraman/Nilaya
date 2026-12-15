// The apps built into this bundle, in no particular order (the menu order is the manifests'). The shell keeps the
// ones that are on (shell/registry.ts); an app that's off is never asked for anything, and its pages are never
// downloaded. Adding a built-in app: its folder under apps/, its app.ts, and a line here.
import type { AppDefinition } from '@nilaya/sdk'
import calendar from './calendar/app'
import contacts from './contacts/app'
import habits from './habits/app'
import photos from './photos/app'
import places from './places/app'
import tasks from './tasks/app'

export const BUILTIN: readonly AppDefinition[] = [calendar, contacts, habits, photos, places, tasks]
