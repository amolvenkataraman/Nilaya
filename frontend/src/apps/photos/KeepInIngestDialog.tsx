// Photos › Libraries › Keep in Ingest (a library's owner): how many days a file stays in the library's Ingest folder
// once the library holds the same bytes, for photos, videos and RAW files apart. A blank field follows the server's
// default ([photos] keep_*_days in nilaya.toml, shown as the placeholder); 0 lets a proven copy go at the next ingest.
// Only ever a file proven identical to one in the library leaves Ingest this way (photos/indeximg.py drop_if_old).
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Button, Dialog, DialogCancel, Field, Input } from '@nilaya/sdk/ui'
import { type KeepDays, type ManagedLibrary, setKeepInIngest } from './libraryApi'

const KINDS = [
  { key: 'photos', label: 'Photos' },
  { key: 'videos', label: 'Videos' },
  { key: 'raw', label: 'RAW files' },
] as const
type Kind = (typeof KINDS)[number]['key']

const text = (v: number | null | undefined) => (v == null ? '' : String(v))

export function KeepInIngestDialog({ lib, defaults, onClose }: { lib: ManagedLibrary; defaults: KeepDays; onClose: () => void }) {
  const qc = useQueryClient()
  const own = lib.keep_in_ingest
  const [days, setDays] = useState<Record<Kind, string>>({ photos: text(own.photos), videos: text(own.videos), raw: text(own.raw) })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const bad = KINDS.some(({ key }) => days[key].trim() !== '' && !(/^\d{1,4}$/.test(days[key].trim()) && Number(days[key]) <= 3650))
  const dirty = KINDS.some(({ key }) => days[key] !== text(own[key]))
  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    if (bad || busy) return
    const value = (k: Kind) => (days[k].trim() === '' ? null : Number(days[k]))
    setBusy(true)
    setError(null)
    setKeepInIngest(qc, lib, { photos: value('photos'), videos: value('videos'), raw: value('raw') })
      .then(onClose)
      .catch((err: Error) => setError(err.message))
      .finally(() => setBusy(false))
  }
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Keep in Ingest: ${lib.name}`}
      width="28rem"
      dirty={dirty}
      footer={
        <>
          <span className="flex-1" />
          <DialogCancel />
          <Button variant="primary" disabled={bad || busy || !dirty} onClick={() => submit()}>
            {busy ? 'Saving…' : 'Save'}
          </Button>
        </>
      }
    >
      <form className="grid gap-3.5" onSubmit={submit}>
        <p className="m-0 text-sm text-muted">
          Once the library holds a file, its copy in the Ingest folder is deleted after this many days. Leave a box empty for the server's
          default; 0 deletes it at the next ingest. Files not yet in the library are never deleted.
        </p>
        {KINDS.map(({ key, label }) => (
          <Field key={key} label={label} hint={days[key].trim() === '' ? `Server default: ${defaults[key]} days` : undefined}>
            <Input
              inputMode="numeric"
              value={days[key]}
              onChange={(e) => setDays({ ...days, [key]: e.target.value })}
              placeholder={`${defaults[key]} (default)`}
              maxLength={4}
              aria-label={`Days ${label.toLowerCase()} stay in Ingest`}
            />
          </Field>
        ))}
        {(bad || error) && (
          <p className="m-0 text-sm text-danger" role="alert">
            {bad ? 'Days are a whole number from 0 to 3650, or empty.' : error}
          </p>
        )}
        <button type="submit" hidden />
      </form>
    </Dialog>
  )
}
