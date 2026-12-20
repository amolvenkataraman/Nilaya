// Import places from a file into a group. A dry run previews what would be added as soon as a file and a group
// are picked.
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from '@nilaya/sdk'
import { Button, Dialog, Field, FileDrop, Icon, Select } from '@nilaya/sdk/ui'
import { type Group, type ImportResult, importPlaces } from './api'

export function ImportDialog({ groups, onClose, onDone }: { groups: Group[]; onClose: () => void; onDone: (groupId: string) => void }) {
  const qc = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [group, setGroup] = useState(groups[0]?.id ?? '')
  const [preview, setPreview] = useState<ImportResult | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const run = async (dry: boolean, f = file, g = group) => {
    if (!f || !g) return
    if (f.size > 5 * 1024 * 1024) return setError('This file is over 5 MB.')
    setBusy(true)
    setError('')
    try {
      const r = await importPlaces(f, g, dry)
      if (dry) setPreview(r)
      else {
        toast.show(`Imported ${r.created} place${r.created === 1 ? '' : 's'}`)
        qc.invalidateQueries({ queryKey: ['places'] })
        onClose()
        onDone(g)
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  // Preview as soon as a file and a group are picked (a dry run: nothing is saved). Run from the change handlers
  // with the new values, so there's no effect racing the state it reads.
  const pick = (f: File | null, g: string) => {
    setPreview(null)
    setError('')
    void run(true, f, g)
  }
  return (
    <Dialog
      open
      onClose={onClose}
      title="Import places"
      width="30rem"
      footer={
        <>
          <span className="flex-1" />
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!preview?.new || busy} onClick={() => run(false)}>
            {preview ? `Import ${preview.new}` : 'Import'}
          </Button>
        </>
      }
    >
      <p className="text-xs text-muted">GeoJSON, KML/KMZ, GPX, Google Takeout (Saved places) or CSV, up to 5 MB. Duplicates are skipped.</p>
      <FileDrop
        accept=".json,.geojson,.kml,.kmz,.gpx,.csv"
        compact={!!file}
        onFile={(f) => {
          if (!f) return
          setFile(f)
          pick(f, group)
        }}
      >
        <Icon name="arrowDown" size={file ? 16 : 22} />
        {file ? (
          <span className="truncate">
            <strong>{file.name}</strong> · Choose another file
          </span>
        ) : (
          <strong>Drop a file here, or browse</strong>
        )}
      </FileDrop>
      <Field label="Into group">
        <Select
          value={group}
          onChange={(e) => {
            const g = e.target.value
            setGroup(g)
            pick(file, g)
          }}
        >
          {groups.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </Select>
      </Field>
      {file && !preview && (
        <Button size="sm" onClick={() => run(true)} disabled={busy}>
          {busy ? 'Reading…' : 'Preview'}
        </Button>
      )}
      {preview && (
        <div className="grid gap-1 rounded-sm bg-surface-2 px-3 py-2 text-sm">
          <span>
            <strong>{preview.format}</strong> file: {preview.found} found · <strong>{preview.new} new</strong> · {preview.duplicates}{' '}
            duplicates
            {preview.invalid ? ` · ${preview.invalid} invalid` : ''}
          </span>
          {preview.sample.length > 0 && (
            <div className="text-xs text-muted">
              {preview.sample.join(', ')}
              {preview.new > preview.sample.length ? '…' : ''}
            </div>
          )}
        </div>
      )}
      {error && (
        <p className="text-xs text-danger" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  )
}
