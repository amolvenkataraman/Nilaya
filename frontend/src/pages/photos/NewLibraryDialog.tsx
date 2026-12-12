// Photos › Libraries › New library (the server's admins): a name, what it holds, and its folder, picked by browsing
// the server's libraries folder (and only that). Folders other libraries use are shown with their library and can't
// be chosen; a new folder can be made inside the one browsed. The server checks the choice again when adding it
// (photos/api_libraries.py: no other library's folder, no links, nothing outside the base).
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Icon } from '../../components/Icon'
import { Button, chipClass, Dialog, Field, FieldGroup, Input, Segmented } from '../../components/ui'
import { cn } from '../../lib/cn'
import { addLibrary, foldersQuery, type LibraryKind } from './libraryApi'

const KINDS = [
  { value: 'photos', label: 'Photos', icon: 'photo' },
  { value: 'screenshots', label: 'Screenshots', icon: 'smartphone' },
] as const
const crumb = 'rounded-xs border-0 bg-transparent px-1 py-0.5 text-left text-xs text-accent hover:bg-accent-soft'
const row = 'flex w-full items-center gap-2.5 rounded-sm border-0 bg-transparent px-2 py-1.5 text-left text-sm text-fg'

/** Why a new folder's name won't do, or null. */
const badName = (n: string) => (n.includes('/') ? 'One folder: no “/”' : n.startsWith('.') ? 'Not a hidden folder' : null)

export function NewLibraryDialog({ base, onClose }: { base: string; onClose: () => void }) {
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [kind, setKind] = useState<LibraryKind>('photos')
  const [path, setPath] = useState('') // the folder browsed, relative to base: "" or "Family/"
  const [fresh, setFresh] = useState('') // a new folder to make in it
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const q = useQuery(foldersQuery(path))
  const here = q.isPlaceholderData ? undefined : q.data
  const newName = fresh.trim()
  const why = newName ? badName(newName) : (here?.why_not ?? null)
  const ready = !!name.trim() && !busy && (newName ? !why : !!here && !why)
  const parts = path.split('/').filter(Boolean)
  const go = (p: string) => {
    setPath(p)
    setFresh('')
    setError(null)
  }
  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    if (!ready) return
    setBusy(true)
    addLibrary(qc, { name: name.trim().slice(0, 64), kind, path: path + newName })
      .then(onClose)
      .catch((err: Error) => setError(err.message))
      .finally(() => setBusy(false))
  }
  return (
    <Dialog
      open
      onClose={onClose}
      title="New library"
      width="34rem"
      dirty={!!name.trim() || !!path}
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
        <Field label="Name">
          <Input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={64}
            required
            autoFocus
            placeholder={kind === 'photos' ? 'e.g. Amol’s phone' : 'e.g. Screenshots'}
          />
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
        <FieldGroup label="Folder" labelId="lib-folder">
          <div className="grid overflow-hidden rounded-md border border-border">
            <nav
              className="flex min-w-0 flex-wrap items-center gap-0.5 border-b border-border bg-surface-2 px-1.5 py-1"
              aria-label="Folder path"
            >
              <button type="button" className={cn(crumb, 'font-mono wrap-anywhere')} onClick={() => go('')} title={base}>
                {base.replace(/\/$/, '') || '/'}
              </button>
              {parts.map((p, i) => (
                <span key={parts.slice(0, i + 1).join('/')} className="flex min-w-0 items-center gap-0.5">
                  <Icon name="chevronRight" size={12} className="flex-none text-muted" />
                  <button
                    type="button"
                    className={cn(crumb, 'max-w-48 truncate')}
                    onClick={() => go(`${parts.slice(0, i + 1).join('/')}/`)}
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
              {q.isError && <li className="p-2 text-sm text-danger">{(q.error as Error).message}</li>}
              {q.data?.folders.map((f) => (
                <li key={f.name}>
                  {f.library ? (
                    <div className={cn(row, 'text-muted')} title={`${f.library} uses this folder`}>
                      <Icon name="folder" size={16} className="flex-none" />
                      <span className="min-w-0 flex-1 truncate">{f.name}</span>
                      <span className={chipClass({ size: 'sm' })}>{f.library}</span>
                    </div>
                  ) : (
                    <button type="button" className={cn(row, 'hover:bg-hover')} onClick={() => go(`${path}${f.name}/`)}>
                      <Icon name="folder" size={16} className="flex-none text-muted" />
                      <span className="min-w-0 flex-1 truncate">{f.name}</span>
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
                placeholder="New folder in here (optional)"
                aria-label="Name of a new folder to make in here"
              />
            </div>
          </div>
          <p className={cn('m-0 flex items-start gap-1.5 text-xs', why ? 'text-danger' : 'text-muted')} role="status">
            <Icon name={why ? 'alert' : 'check'} size={12} className="mt-0.5 flex-none" />
            <span className="min-w-0 wrap-anywhere">
              {why ??
                (here || newName
                  ? `${newName ? 'A new folder: ' : ''}${base}${path}${newName}${newName ? '/' : ''}, with an Ingest folder for new files`
                  : 'Loading…')}
            </span>
          </p>
        </FieldGroup>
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
