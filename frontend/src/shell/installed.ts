// Installed apps' web code (docs/APPS.md › The web side of an app). An app installed with `manage.py app install`
// ships its pages as one built ES module, served from /static/apps/<id>/ and named in the page's list of what's on
// (lib/apps.ts: `module`, and `style` for its stylesheet). Its default export is its definition, defineApp({ ... }),
// as a built-in app's app.ts is. It imports React, React DOM, React Router, React Query and '@nilaya/sdk' by bare
// name, and the page's import map (nilaya/spa.py, from the build's importmap.json: vite.config.ts) points those at
// this build's own chunks, so it shares one React, one router and one query cache with the built-in apps.
//
// Signed in, the shell loads them before it builds the router (main.tsx) and hands their definitions to the registry,
// so their routes, menu entry, palette, Home cards and settings are there from the first render, like a built-in
// app's. A module that doesn't load (missing, throws, imports something the map doesn't offer), a stylesheet that
// doesn't, or a default export that isn't the app's definition, leaves that app out with a console error: it's off
// for this page (no menu entry, no routes, nothing in the palette), and the shell carries on without it.
import { APPS_ON, type AppEntry, dropApp } from '../lib/apps'
import type { AppDefinition } from '../sdk/app'
import { addApps } from './registry'

/** What a definition's lists must be (each optional): arrays of objects, or (palette, exports) loaders. */
const LISTS = ['routes', 'home', 'settings', 'create', 'links', 'shortcuts', 'feeds'] as const
const isObject = (x: unknown): x is Record<string, unknown> => typeof x === 'object' && x !== null && !Array.isArray(x)

/** Why a module's default export isn't the definition of the installed app `app`, or null when it is. The shell
 *  checks the shape it relies on (TypeScript checked the rest when the app was built): its id, its lists, and that its
 *  pages are signed-in pages under its manifest's routes (the only paths the server serves it at). */
export function whyNot(def: unknown, app: AppEntry): string | null {
  if (!isObject(def)) return "its default export isn't a definition (export default defineApp({ ... }))"
  if (def.id !== app.id) return `its definition's id is ${JSON.stringify(def.id)}, not ${JSON.stringify(app.id)}`
  for (const key of LISTS) if (def[key] !== undefined && !Array.isArray(def[key])) return `its ${key} isn't a list`
  for (const r of (def.routes ?? []) as unknown[]) {
    if (!isObject(r) || typeof r.path !== 'string' || typeof r.page !== 'function') return 'a route without a path or page'
    if (!app.routes.includes(r.path.split('/')[1]))
      return `its route ${r.path} isn't under its manifest's routes (${app.routes.join(', ')})`
    if ((r.access ?? 'app') !== 'app') return `its route ${r.path} isn't a signed-in page (installed apps have no public pages)`
  }
  if (def.palette !== undefined && !isObject(def.palette)) return "its palette isn't an object"
  if (def.exports !== undefined && typeof def.exports !== 'function') return "its exports aren't a loader"
  return null
}

export interface Loaders {
  /** Imports a module by URL. */
  module: (url: string) => Promise<{ default?: unknown }>
  /** Loads a stylesheet by URL. */
  style: (url: string) => Promise<void>
}

/** A <link rel="stylesheet"> in the head, resolved once it has loaded (removed again if it fails). */
function linkStyle(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const link = Object.assign(document.createElement('link'), { rel: 'stylesheet', href: url })
    link.onload = () => resolve()
    link.onerror = () => {
      link.remove()
      reject(new Error(`${url} didn't load`))
    }
    document.head.append(link)
  })
}

const BROWSER: Loaders = { module: (url) => import(/* @vite-ignore */ url), style: linkStyle }

/** Loads each app's module and stylesheet, in parallel: the definitions that check out, and the ids of the apps that
 *  didn't (each with a console error). Never throws. */
export async function loadApps(apps: readonly AppEntry[], load: Loaders = BROWSER) {
  const results = await Promise.all(
    apps.map(async (app): Promise<AppDefinition | string> => {
      try {
        const [mod] = await Promise.all([load.module(app.module!), app.style && load.style(app.style)])
        const why = whyNot(mod.default, app)
        if (why) throw new Error(why)
        return mod.default as AppDefinition
      } catch (e) {
        console.error(`Nilaya: the app "${app.id}" didn't load (${app.module}), so it's left out:`, e)
        return app.id
      }
    }),
  )
  return {
    loaded: results.filter((r): r is AppDefinition => typeof r !== 'string'),
    failed: results.filter((r): r is string => typeof r === 'string'),
  }
}

/** The installed apps that are on, loaded into the registry (those that didn't load are dropped). */
export async function loadInstalled(load: Loaders = BROWSER): Promise<void> {
  const apps = APPS_ON.filter((a) => a.module)
  if (!apps.length) return
  const { loaded, failed } = await loadApps(apps, load)
  for (const id of failed) dropApp(id)
  addApps(loaded)
}
