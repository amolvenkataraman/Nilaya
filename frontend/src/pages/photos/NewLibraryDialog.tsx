// Photos › Libraries › New library (the server's admins): its folder, picked by browsing the server's libraries
// folder (and only that), then a name (the folder's, until one is typed), what it holds and, for photos, where its
// screenshots go. The picker shows which folders other libraries use and why the others can't be chosen, and warns
// when a folder already holds files (a library imports only what arrives in its Ingest folder). The server checks
// it all again when adding it (photos/api_libraries.py: no other library's folder, no links, nothing outside the base).
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { Icon } from '../../components/Icon'
import { Button, chipClass, Dialog, Field, FieldGroup, Input, Segmented, Select } from '../../components/ui'
import { cn } from '../../lib/cn'
import { plural } from '../../lib/format'
import { addLibrary, foldersQuery, type LibraryKind, type ManagedLibrary } from './libraryApi'

const KINDS = [
  { value: 'photos', label: 'Photos', icon: 'photo' },
  { value: 'screenshots', label: 'Screenshots', icon: 'smartphone' },
] as const
const crumb = 'rounded-xs border-0 bg-transparent px-1 py-0.5 text-left text-xs text-accent hover:bg-accent-soft'
const row = 'flex w-full items-center gap-2.5 rounded-sm border-0 bg-transparent px-2 py-1.5 text-left text-sm text-fg'

/** Why a new folder's name won't do, or null. */
const badName = (n: string) => (n.includes('/') ? 'One folder: no “/”' : n.startsWith('.') ? 'Not a hidden folder' : null)

export function NewLibraryDialog({
  base,
  targets,
  onClose,
  onAdded,
}: {
  base: string
  /** Screenshot libraries a new photo library may send its screenshots to (ones you own or edit). */
  targets: ManagedLibrary[]
  onClose: () => void
  onAdded: (lib: ManagedLibrary) => void
}) {
  const qc = useQueryClient()
  const [name, setName] = useState<string | null>(null) // null: the folder's name
  const [kind, setKind] = useState<LibraryKind>('photos')
  const [shotsTo, setShotsTo] = useState('') // a screenshot library's id, or "": they stay photos
  const [path, setPath] = useState('') // the folder browsed, relative to base: "" or "Family/"
  const [fresh, setFresh] = useState('') // a new folder to make in it
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const picker = useRef<HTMLDivElement>(null)
  const refocus = useRef(true) // on opening, and after a folder is opened from the keyboard: focus the list
  const q = useQuery(foldersQuery(path))
  const here = q.isPlaceholderData ? undefined : q.data
  const newName = fresh.trim()
  const parts = path.split('/').filter(Boolean)
  const root = base.split('/').filter(Boolean).at(-1) ?? base // the base's own name ("photos")
  const shown = name ?? (newName || parts.at(-1) || '')
  const why = newName ? badName(newName) : (here?.why_not ?? null)
  const ready = !!shown.trim() && !busy && (newName ? !why : !!here && !why)
  useEffect(() => {
    if (!here || !refocus.current) return
    refocus.current = false
    picker.current?.querySelector<HTMLElement>('ul button, input')?.focus()
  }, [here])
  const go = (p: string, e?: { detail: number }) => {
    refocus.current = e?.detail === 0 // a click has a detail; Enter or Space on a button doesn't
    setPath(p)
    setFresh('')
    setError(null)
  }
  const up = parts.length
    ? parts
        .slice(0, -1)
        .map((p) => `${p}/`)
        .join('')
    : null
  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    if (!ready) return
    setBusy(true)
    const screenshots_to = kind === 'photos' && shotsTo ? Number(shotsTo) : null
    addLibrary(qc, { name: shown.trim().slice(0, 64), kind, path: path + newName, screenshots_to })
      .then((made) => {
        onAdded(made)
        onClose()
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setBusy(false))
  }
  const where = `${path}${newName}${newName ? '/' : ''}`
  return (
    <Dialog
      open
      onClose={onClose}
      title="New library"
      width="34rem"
      dirty={!!name?.trim() || !!path || !!newName}
      footer={
        <>
          <span className="flex-1" />
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!ready} onClick={() => submit()}>
            {busy ? 'Adding…' : 'Add library'}
          </Button>
        </>
      }
    >
      <form className="grid gap-3.5" onSubmit={submit}>
        <FieldGroup label="Folder" labelId="lib-folder">
          <div ref={picker} className="grid overflow-hidden rounded-md border border-border">
            <nav
              className="flex min-w-0 flex-wrap items-center gap-0.5 border-b border-border bg-surface-2 px-1.5 py-1"
              aria-label="Folder path"
            >
              <button type="button" className={cn(crumb, 'flex items-center gap-1')} onClick={(e) => go('', e)} title={base}>
                <Icon name="home" size={12} className="flex-none" />
                {root}
              </button>
              {parts.map((p, i) => (
                <span key={parts.slice(0, i + 1).join('/')} className="flex min-w-0 items-center gap-0.5">
                  <Icon name="chevronRight" size={12} className="flex-none text-muted" />
                  <button
                    type="button"
                    className={cn(crumb, 'max-w-48 truncate')}
                    aria-current={i === parts.length - 1 ? 'location' : undefined}
                    onClick={(e) => go(`${parts.slice(0, i + 1).join('/')}/`, e)}
                  >
                    {p}
                  </button>
                </span>
              ))}
            </nav>
            <ul
              className={cn('m-0 grid max-h-60 list-none content-start overflow-auto p-1', q.isFetching && 'opacity-70')}
              aria-labelledby="lib-folder"
            >
              {up !== null && (
                <li>
                  <button type="button" className={cn(row, 'text-muted hover:bg-hover')} onClick={(e) => go(up, e)}>
                    <Icon name="arrowUp" size={16} className="flex-none" />
                    <span className="min-w-0 flex-1 truncate">Up to {parts.at(-2) ?? root}</span>
                  </button>
                </li>
              )}
              {q.isError && <li className="p-2 text-sm text-danger">{(q.error as Error).message}</li>}
              {q.data?.folders.map((f) => (
                <li key={f.name}>
                  {f.library ? (
                    <div className={cn(row, 'text-muted')} title={f.why_not ?? undefined}>
                      <Icon name="folder" size={16} className="flex-none" />
                      <span className="min-w-0 flex-1 truncate">{f.name}</span>
                      <span className={chipClass({ size: 'sm' })}>
                        <span className="sr-only">Used by </span>
                        {f.library}
                      </span>
                    </div>
                  ) : (
                    <button type="button" className={cn(row, 'hover:bg-hover')} onClick={(e) => go(`${path}${f.name}/`, e)}>
                      <Icon name="folder" size={16} className="flex-none text-muted" />
                      <span className="min-w-0 flex-1 truncate">{f.name}</span>
                      {f.why_not && <span className="flex-none truncate text-xs text-muted">{f.why_not}</span>}
                      <Icon name="chevronRight" size={14} className="flex-none text-muted" />
                    </button>
                  )}
                </li>
              ))}
              {q.data && !q.data.folders.length && <li className="p-2 text-sm text-muted">No folders in here.</li>}
              {q.data?.more && <li className="p-2 text-xs text-muted">Only the first {q.data.folders.length} are listed.</li>}
            </ul>
            <div className="flex items-center gap-2 border-t border-border px-2 py-1.5">
              <Icon name="plus" size={14} className="flex-none text-muted" />
              <Input
                size="sm"
                variant="ghost"
                value={fresh}
                onChange={(e) => setFresh(e.target.value)}
                maxLength={255}
                placeholder="Or make a new folder in here"
                aria-label="Name of a new folder to make in here"
              />
            </div>
          </div>
          <Status why={why} here={!!here || !!newName} where={where} fresh={!!newName} base={base} />
          {here && !newName && !why && here.files > 0 && (
            <p className="m-0 flex items-start gap-1.5 text-xs text-warning">
              <Icon name="alert" size={12} className="mt-0.5 flex-none" />
              <span>
                It already holds {plural(here.files, 'file')}
                {here.files_more && ' or more'}. A library imports only what arrives in its Ingest folder: move them into Ingest to add
                them.
              </span>
            </p>
          )}
        </FieldGroup>
        <Field label="Name">
          <Input value={shown} onChange={(e) => setName(e.target.value)} maxLength={64} required placeholder="Named after its folder" />
        </Field>
        <FieldGroup
          label="Holds"
          hint={
            kind === 'photos'
              ? 'Photos and videos, in the timeline.'
              : 'Screenshots and screen recordings, kept apart from photos. Photo libraries can send theirs here.'
          }
        >
          <Segmented label="What the library holds" value={kind} onChange={setKind} options={KINDS} className="justify-self-start" />
        </FieldGroup>
        {kind === 'photos' && targets.length > 0 && (
          <Field
            label="Screenshots in it"
            hint={
              shotsTo
                ? 'Screenshots that arrive go there; ones that only look like screenshots are listed for you to check.'
                : 'Nothing is checked; you can change this later.'
            }
          >
            <Select value={shotsTo} onChange={(e) => setShotsTo(e.target.value)}>
              <option value="">Stay photos</option>
              {targets.map((t) => (
                <option key={t.id} value={t.id}>
                  Go to {t.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        {error && (
          <p className="m-0 text-sm text-danger" role="alert">
            {error}
          </p>
        )}
        <button type="submit" hidden />
      </form>
    </Dialog>
  )
}

/** The line under the picker: the folder the library will use, or why it can't (a prompt, not an error, at the top). */
function Status({ why, here, where, fresh, base }: { why: string | null; here: boolean; where: string; fresh: boolean; base: string }) {
  const top = !where
  const icon = top ? 'info' : why ? 'alert' : 'check'
  return (
    <p className={cn('m-0 flex items-start gap-1.5 text-xs', why && !top ? 'text-danger' : 'text-muted')} role="status">
      <Icon name={icon} size={12} className="mt-0.5 flex-none" />
      <span className="min-w-0 wrap-anywhere">
        {top ? (
          'Open the folder for the library, or make a new one.'
        ) : why ? (
          why
        ) : here ? (
          <>
            {fresh ? 'Makes ' : 'Uses '}
            <span className="font-mono text-fg" title={base + where}>
              {where}
            </span>
            , with an Ingest folder for new files.
          </>
        ) : (
          'Loading…'
        )}
      </span>
    </p>
  )
}
