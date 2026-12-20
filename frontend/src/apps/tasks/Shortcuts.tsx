// Tasks keyboard shortcuts: the "?" help dialog and the page's key handler, both from the command table
// (commands.ts). One window keydown listener in the capture phase, so on this page "/" and "q" reach the page's own
// search and quick add before the app-wide shortcuts; "g" stays shared (g + an app letter still works
// unless the letter is one of the Tasks "go to" keys).
import { useEffect, useRef } from 'react'
import { layerOpen } from '@nilaya/sdk'
import { Dialog, isTyping, Kbd } from '@nilaya/sdk/ui'
import { COMMANDS, type CommandId, GROUPS } from './commands'

export function ShortcutsDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="Keyboard shortcuts" width="40rem">
      <div className="grid grid-cols-[repeat(auto-fit,minmax(15rem,1fr))] gap-x-6 gap-y-4">
        {GROUPS.map((g) => (
          <section key={g}>
            <h3 className="mb-1.5 text-xs tracking-[0.05em] text-muted uppercase">{g}</h3>
            <dl className="m-0 grid gap-1">
              {COMMANDS.filter((c) => c.group === g).map((c) => (
                <div key={c.shown} className="flex items-center gap-3 text-sm">
                  <dt className="flex min-w-22 items-center gap-1 text-muted">
                    {c.shown.split(' ').map((part, i) =>
                      (part === '/' && c.shown !== '/') || part === '–' ? (
                        // biome-ignore lint/suspicious/noArrayIndexKey: parts of a fixed string
                        <span key={i}> {part} </span>
                      ) : (
                        // biome-ignore lint/suspicious/noArrayIndexKey: parts of a fixed string
                        <Kbd key={i}>{part}</Kbd>
                      ),
                    )}
                  </dt>
                  <dd className="m-0">{c.label}</dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>
    </Dialog>
  )
}

/** What each command does on this page: return false when it doesn't apply now (the key then passes on). */
export type CommandHandlers = Record<CommandId, (key: string, arg?: string) => boolean>

const byKey = new Map(COMMANDS.flatMap((c) => c.keys.map((k) => [k, c] as const)))

/** Runs the matching command for plain key presses outside fields and dialogs. A handled key is stopped
 *  (Escape keeps propagating, so overlays below still see it). */
export function useTaskKeys(handlers: CommandHandlers) {
  const ref = useRef(handlers)
  ref.current = handlers
  useEffect(() => {
    const run = (key: string) => {
      const c = byKey.get(key)
      return !!c && ref.current[c.id](key, c.arg)
    }
    let prefix: string | null = null
    let timer = 0
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.altKey || isTyping(e)) return
      // Keys typed inside a dialog, menu or popover belong to it (not the task drawer: j/k and d work there).
      if ((e.target as HTMLElement | null)?.closest?.('.dialog,.menu')) return
      if (layerOpen(['dialog', 'menu']) && e.key !== 'Escape') return
      if (e.ctrlKey || e.metaKey) {
        if (e.key.toLowerCase() === 'a' && run('ctrl+a')) e.preventDefault()
        return
      }
      if (prefix) {
        const p = prefix
        prefix = null
        clearTimeout(timer)
        if (run(`${p}:${e.key}`)) {
          e.preventDefault()
          e.stopPropagation()
        }
        return
      }
      if (e.key === 'g' || e.key === 'v') {
        prefix = e.key
        timer = window.setTimeout(() => {
          prefix = null
        }, 1200)
        if (e.key === 'v') e.stopPropagation()
        return // "g" also reaches the app-wide "go to app" shortcut
      }
      if (run(e.key)) {
        e.preventDefault()
        if (e.key !== 'Escape') e.stopPropagation()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => {
      window.removeEventListener('keydown', onKey, true)
      clearTimeout(timer)
    }
  }, [])
}
