// Root of the signed-in app: global providers (command palette, the apps' create dialogs, hotkeys). Each app route renders
// its own chrome with <AppPage> (shell/AppPage.tsx), G Suite style.
import { Fragment, Suspense, useEffect, useMemo, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router'
import { useHotkey } from '../components/ui'
import { type LayerKind, layerOpen } from '../components/layers'
import { useMe } from '../lib/account'
import { useDisplayVersion } from '../lib/display'
import { CommandPalette } from './CommandPalette'
import { type Globals, GlobalsContext } from './globals'
import { menu } from './nav'
import { CREATE, DIALOGS } from './registry'

/** Create entries with a key of their own ("q": New task). */
const KEYED = CREATE.filter((c) => c.key)

// Every overlay, the task drawer included: q and / belong to whatever is open.
const OVERLAYS: readonly LayerKind[] = ['dialog', 'menu', 'drawer', 'viewer', 'palette']

export function Shell() {
  const [palette, setPalette] = useState(false)
  const [creating, setCreating] = useState<string | null>(null)
  const navigate = useNavigate()
  const location = useLocation()

  // Ctrl/Cmd-K anywhere; "/" when not typing; "g" then a letter jumps (Linear-style); an app's create key ("q": a
  // task) opens its dialog, or goes to its page.
  useHotkey(
    (e) => (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k',
    (e) => {
      e.preventDefault()
      setPalette((p) => !p)
    },
    true,
  )
  useHotkey(
    (e) => e.key === '/' && !e.metaKey && !e.ctrlKey && !layerOpen(OVERLAYS),
    (e) => {
      e.preventDefault()
      setPalette(true)
    },
  )
  useHotkey(
    (e) => !e.metaKey && !e.ctrlKey && !e.altKey && KEYED.some((c) => c.key === e.key) && !layerOpen(OVERLAYS),
    (e) => {
      const c = KEYED.find((k) => k.key === e.key)!
      e.preventDefault()
      if (c.dialog) setCreating(c.id)
      else if (c.to) navigate(c.to)
    },
  )
  const [gPending, setG] = useState(false)
  useHotkey(
    (e) => !e.metaKey && !e.ctrlKey && !e.altKey && (e.key === 'g' || gPending),
    (e) => {
      if (e.key === 'g' && !gPending) {
        setG(true)
        setTimeout(() => setG(false), 900)
        return
      }
      setG(false)
      const hit = menu().keys.find((n) => n.key === e.key)
      if (hit) {
        e.preventDefault()
        navigate(hit.to)
      }
    },
  )

  // biome-ignore lint/correctness/useExhaustiveDependencies: runs on navigation, which the pathname stands for
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [location.pathname])

  const globals = useMemo<Globals>(() => ({ openPalette: () => setPalette(true), openCreate: setCreating }), [])
  // A change to the time, date or distance format remounts the page, so memoized rows and cached labels are rebuilt
  // with it (lib/display); queries are cached, so it repaints at once. Not Settings: that's where the change is
  // made, and a remount would take focus away from the control just used.
  const version = useDisplayVersion()
  const display = location.pathname.startsWith('/settings') ? 'settings' : version
  // The page waits for /me the first time (a new tab; a reload has it from the saved cache), so it mounts once, in the
  // account's formats, instead of again when /me arrives. If /me fails it goes ahead with the browser's.
  const me = useMe()
  const loading = <div className="app-loading" aria-busy="true" />
  return (
    <GlobalsContext.Provider value={globals}>
      <Suspense fallback={loading}>
        {me.data || me.isError ? (
          <Fragment key={display}>
            <Outlet />
          </Fragment>
        ) : (
          loading
        )}
      </Suspense>
      {/* Mounted only while open, so their queries (projects, task search) cost nothing on other pages. */}
      {palette && (
        <CommandPalette
          open
          onClose={() => setPalette(false)}
          onCreate={(id) => {
            setPalette(false)
            setCreating(id)
          }}
        />
      )}
      {creating && <CreateDialog id={creating} onClose={() => setCreating(null)} />}
    </GlobalsContext.Provider>
  )
}

function CreateDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const Dialog = DIALOGS.get(id)
  return Dialog ? <Dialog open onClose={onClose} /> : null
}
