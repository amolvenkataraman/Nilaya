// Naming the app screenshots were taken in: typed, or one of the apps already used (most screenshots first). For
// screenshots whose name didn't say, and for renaming one everywhere (filter by it, select all, set the new name).
// Seeing an app's look over time is then its filter with oldest first.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Dialog, DialogCancel, Input } from '../../../components/ui'
import { plural } from '../../../lib/format'
import { setShotApp, shotSummaryQuery } from './api'

const row =
  'flex w-full items-center gap-2 rounded-sm border-0 bg-transparent px-2 py-1.25 text-left text-sm text-fg hover:bg-hover disabled:opacity-60'

export function AppDialog({
  ids,
  current = '',
  onClose,
  onDone,
}: {
  ids: string[]
  current?: string
  onClose: () => void
  onDone?: () => void
}) {
  const qc = useQueryClient()
  const apps = useQuery(shotSummaryQuery).data?.apps ?? []
  const [app, setApp] = useState(current)
  const [busy, setBusy] = useState(false)
  const typed = app.trim().toLowerCase()
  const matches = apps.filter((a) => a.name.toLowerCase().includes(typed) && a.name !== app.trim()).slice(0, 8)
  const save = async (name: string) => {
    const trimmed = name.trim()
    // "chrome" is the "Chrome" already there, not a second app
    const same = apps.find((a) => a.name.toLowerCase() === trimmed.toLowerCase())?.name
    setBusy(true)
    const r = await setShotApp(qc, ids, same ?? trimmed)
    setBusy(false)
    if (r) {
      onDone?.()
      onClose()
    }
  }
  const what = ids.length === 1 ? 'this screenshot' : `these ${plural(ids.length, 'screenshot')}`
  return (
    <Dialog
      open
      onClose={onClose}
      title={current ? `App of ${what}` : `Which app ${ids.length === 1 ? 'is' : 'are'} ${what} from?`}
      width="26rem"
      dirty={app.trim() !== current}
      footer={
        <>
          {current && (
            <Button variant="ghost" disabled={busy} onClick={() => save('')}>
              Take app off
            </Button>
          )}
          <span className="flex-1" />
          <DialogCancel />
          <Button variant="primary" disabled={busy || !app.trim() || app.trim() === current} onClick={() => save(app)}>
            Save app
          </Button>
        </>
      }
    >
      <form
        className="grid gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (app.trim() && app.trim() !== current) save(app)
        }}
      >
        <Input
          value={app}
          onChange={(e) => setApp(e.target.value)}
          placeholder="An app, e.g. Instagram"
          aria-label="App"
          autoFocus
          autoComplete="off"
          maxLength={64}
        />
        {matches.length > 0 && (
          <ul className="grid max-h-60 gap-px overflow-y-auto" aria-label="Apps you've used">
            {matches.map((a) => (
              <li key={a.name}>
                <button type="button" className={row} disabled={busy} onClick={() => save(a.name)}>
                  <span className="min-w-0 flex-1 truncate">{a.name}</span>
                  <span className="text-xs text-muted tabular-nums">{a.count}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-muted">To see how an app looked over time, filter by it and turn on Oldest first.</p>
      </form>
    </Dialog>
  )
}
