// Add or edit a place: name, category, group, status, rating, address, coordinates and notes. Closing with
// unsaved changes asks first.
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { Button, Confirm, Dialog, DialogCancel, Field, FieldRow, Input, Select, Textarea } from '../../components/ui'
import { type Group, type Place, type PlaceCategory, type PlaceInput, STATUSES, stars, useDeletePlace, useSavePlace } from './api'

export type Draft = Partial<PlaceInput> & { id?: string }

export function PlaceDialog({
  draft,
  groups,
  categories,
  onClose,
  onSaved,
  onDeleted,
}: {
  draft: Draft
  groups: Group[]
  categories: PlaceCategory[]
  onClose: () => void
  onSaved: (p: Place) => void
  onDeleted: () => void
}) {
  const [initial] = useState(() => ({
    name: draft.name ?? '',
    group_id: String(draft.group_id ?? groups[0]?.id ?? ''),
    category: draft.category ?? 'other',
    latitude: draft.latitude != null ? String(+draft.latitude.toFixed(6)) : '',
    longitude: draft.longitude != null ? String(+draft.longitude.toFixed(6)) : '',
    address: draft.address ?? '',
    description: draft.description ?? '',
    notes: draft.notes ?? '',
    rating: String(draft.rating ?? ''),
    status: draft.status ?? 'saved',
    visited_on: draft.visited_on ?? '',
  }))
  const [f, setF] = useState(initial)
  const [confirm, setConfirm] = useState(false)
  const save = useSavePlace()
  const remove = useDeletePlace()
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }))
  const lat = Number(f.latitude)
  const lon = Number(f.longitude)
  const latOk = f.latitude.trim() !== '' && Number.isFinite(lat) && lat >= -90 && lat <= 90
  const lonOk = f.longitude.trim() !== '' && Number.isFinite(lon) && lon >= -180 && lon <= 180
  const valid = f.name.trim() && f.group_id && latOk && lonOk
  const editing = !!draft.id
  const dirty = !save.isPending && JSON.stringify(f) !== JSON.stringify(initial)

  const submit = () => {
    if (!valid) return
    const body: Partial<PlaceInput> = {
      name: f.name.trim(),
      group_id: Number(f.group_id),
      category: f.category,
      latitude: lat,
      longitude: lon,
      address: f.address.trim() || null,
      description: f.description.trim(),
      notes: f.notes.trim(),
      rating: f.rating ? Number(f.rating) : editing ? 0 : null,
      status: f.status,
    }
    // Visited with no date: leave it to the server (keeps the old date, or today for a new visit).
    if (f.status !== 'visited') body.visited_on = null
    else if (f.visited_on) body.visited_on = f.visited_on
    save.mutate(
      { id: draft.id, body },
      {
        onSuccess: (p) => {
          onSaved(p)
          onClose()
        },
      },
    )
  }

  return (
    <>
      <Dialog
        open
        onClose={onClose}
        dirty={dirty}
        title={editing ? 'Edit place' : 'New place'}
        width="34rem"
        footer={
          <>
            {editing && (
              <Button variant="danger" onClick={() => setConfirm(true)}>
                <Icon name="trash" size={14} />
                Delete
              </Button>
            )}
            <span className="flex-1" />
            <DialogCancel />
            <Button variant="primary" disabled={!valid || save.isPending} onClick={submit}>
              {editing ? 'Save' : 'Add place'}
            </Button>
          </>
        }
      >
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault()
            submit()
          }}
        >
          <Field label="Name">
            <Input value={f.name} onChange={set('name')} maxLength={200} required autoFocus placeholder="e.g. Lazeez" />
          </Field>
          <FieldRow>
            <Field label="Category">
              <Select value={f.category} onChange={set('category')}>
                {categories.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Group">
              <Select value={f.group_id} onChange={set('group_id')}>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </Select>
            </Field>
          </FieldRow>
          <FieldRow>
            <Field label="Status">
              <Select value={f.status} onChange={set('status')}>
                {STATUSES.map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.label}
                  </option>
                ))}
              </Select>
            </Field>
            {f.status === 'visited' && (
              <Field label="Visited on">
                <Input type="date" value={f.visited_on} onChange={set('visited_on')} />
              </Field>
            )}
            <Field label="Rating">
              <Select value={f.rating} onChange={set('rating')}>
                <option value="">No rating</option>
                {[5, 4, 3, 2, 1].map((n) => (
                  <option key={n} value={n}>
                    {stars(n)}
                  </option>
                ))}
              </Select>
            </Field>
          </FieldRow>
          <Field label="Address">
            <Input value={f.address} onChange={set('address')} maxLength={300} />
          </Field>
          <FieldRow>
            <Field label="Latitude" error={!latOk && f.latitude !== '' ? 'Between -90 and 90' : null}>
              <Input
                className="tabular-nums"
                inputMode="decimal"
                value={f.latitude}
                onChange={set('latitude')}
                aria-invalid={!latOk && f.latitude !== ''}
              />
            </Field>
            <Field label="Longitude" error={!lonOk && f.longitude !== '' ? 'Between -180 and 180' : null}>
              <Input
                className="tabular-nums"
                inputMode="decimal"
                value={f.longitude}
                onChange={set('longitude')}
                aria-invalid={!lonOk && f.longitude !== ''}
              />
            </Field>
          </FieldRow>
          {(f.latitude === '' || f.longitude === '') && (
            <p className="text-xs text-muted">Tip: close this and click the map to fill in the coordinates.</p>
          )}
          <Field label="Description">
            <Input value={f.description} onChange={set('description')} maxLength={500} />
          </Field>
          <Field label="Notes">
            <Textarea value={f.notes} onChange={set('notes')} rows={3} maxLength={2000} />
          </Field>
          <button type="submit" hidden />
        </form>
      </Dialog>
      <Confirm
        open={confirm}
        title={`Delete "${draft.name}"?`}
        body="This place will be removed from its group."
        onClose={() => setConfirm(false)}
        onConfirm={() =>
          remove.mutate(draft as Place, {
            onSuccess: () => {
              onDeleted()
              onClose()
            },
          })
        }
      />
    </>
  )
}
