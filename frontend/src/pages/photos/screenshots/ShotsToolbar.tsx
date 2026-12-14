// The Screenshots page's top bar, laid out like the photo grids': the search box (file names and apps), Filters
// (device, resolution, app or none, library, dates, recordings, order; the photo filters' drawer), Select, the
// thumbnail label and size.
// Search and filters live in the URL, so the page reads them from there.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { Field, FieldGroup, FieldRow, Input, Select, Switch } from '../../../components/ui'
import { choice, FilterButton, FilterDrawer } from '../Filters'
import type { Zoom } from '../PhotoStream'
import { SearchBox, type SearchScope } from '../Search'
import { LabelMenu, SelectToggle, ZoomSwitch } from '../ToolbarControls'
import { DEVICE_LABELS, fmtResolution, readShotFilters, SHOT_FILTERS, type ShotFilters, shotSummaryQuery } from './api'
import { shotSelection } from './ShotsBar'
import { shotLabel } from './shotLabel'

const PATH = '/photos/screenshots'
/** The App filter's choice for screenshots without one: no app name starts with a space (they're trimmed). */
const NO_APP = ' none'

/** The page's URL for these params (the viewer's ?photo= dropped: a new list closes it). */
export function shotsHref(params: URLSearchParams) {
  const p = new URLSearchParams(params)
  p.delete('photo')
  return p.toString() ? `${PATH}?${p}` : PATH
}

export const shotSearch: SearchScope = {
  href: (q, params) => {
    const p = new URLSearchParams(params)
    if (q) p.set('q', q)
    else p.delete('q')
    return shotsHref(p)
  },
  placeholder: 'Search names and apps…',
  label: 'Search screenshots',
  title: 'File names and the apps in them ( / to focus, Esc to clear)',
}

export function ShotsTopbar({ zoom, setZoom }: { zoom: Zoom; setZoom: (z: Zoom) => void }) {
  const [params] = useSearchParams()
  return (
    <>
      <SearchBox scope={shotSearch} />
      <FilterButton count={SHOT_FILTERS.filter((k) => params.get(k)).length} drawer={(close) => <ShotFiltersDrawer onClose={close} />} />
      <SelectToggle selection={shotSelection} noun="screenshots" />
      <LabelMenu pref={shotLabel} />
      <ZoomSwitch zoom={zoom} setZoom={setZoom} />
    </>
  )
}

function ShotFiltersDrawer({ onClose }: { onClose: () => void }) {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const s = useQuery(shotSummaryQuery).data
  const [f, setF] = useState(() => readShotFilters(params))
  const set = (k: keyof ShotFilters, v: string) => setF((x) => ({ ...x, [k]: v }))
  const apply = () => {
    const p = new URLSearchParams()
    for (const [k, v] of Object.entries(f)) if (v) p.set(k, v)
    navigate(shotsHref(p))
    onClose()
  }
  return (
    <FilterDrawer
      label="Screenshot filters"
      apply="Show screenshots"
      onApply={apply}
      onClear={() => setF((x) => ({ ...readShotFilters(new URLSearchParams()), q: x.q }))}
      onClose={onClose}
    >
      {s && s.devices.length > 0 && (
        <FieldGroup label="Device">
          <div className="flex flex-wrap gap-1">
            {s.devices.map((d) => {
              const on = f.device === d.name
              return (
                <button key={d.name} type="button" className={choice(on)} aria-pressed={on} onClick={() => set('device', on ? '' : d.name)}>
                  {DEVICE_LABELS[d.name] ?? d.name} <span className="text-muted">{d.count}</span>
                </button>
              )
            })}
          </div>
        </FieldGroup>
      )}
      <FieldRow>
        <Field label="App">
          <Select
            value={f.no_app ? NO_APP : f.app}
            onChange={(e) => {
              const v = e.target.value
              setF((x) => ({ ...x, app: v === NO_APP ? '' : v, no_app: v === NO_APP ? 'true' : '' }))
            }}
          >
            <option value="">Any app</option>
            {!!s?.no_app && <option value={NO_APP}>No app yet · {s.no_app}</option>}
            {(s?.apps ?? []).map((a) => (
              <option key={a.name} value={a.name}>
                {a.name} · {a.count}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Resolution">
          <Select value={f.resolution} onChange={(e) => set('resolution', e.target.value)}>
            <option value="">Any size</option>
            {(s?.resolutions ?? []).map((r) => {
              const [w, h] = r.name.split('x')
              return (
                <option key={r.name} value={r.name}>
                  {fmtResolution(w, h)} · {r.count}
                </option>
              )
            })}
          </Select>
        </Field>
      </FieldRow>
      <Switch checked={f.video === 'true'} onChange={(v) => set('video', v ? 'true' : '')} label="Screen recordings only" />
      <FieldRow>
        <Field label="Taken on or after">
          <Input type="date" value={f.start} max={f.end || undefined} onChange={(e) => set('start', e.target.value)} />
        </Field>
        <Field label="Taken on or before">
          <Input type="date" value={f.end} min={f.start || undefined} onChange={(e) => set('end', e.target.value)} />
        </Field>
      </FieldRow>
      <Switch checked={f.order === 'oldest'} onChange={(v) => set('order', v ? 'oldest' : '')} label="Oldest first" />
      {s && s.libraries.length > 1 && (
        <FieldGroup label="Library">
          <div className="flex flex-wrap gap-1">
            {s.libraries.map((l) => {
              const on = f.library === String(l.id)
              return (
                <button
                  key={l.id}
                  type="button"
                  className={choice(on)}
                  aria-pressed={on}
                  onClick={() => set('library', on ? '' : String(l.id))}
                >
                  {l.name} <span className="text-muted">{l.count}</span>
                </button>
              )
            })}
          </div>
        </FieldGroup>
      )}
    </FilterDrawer>
  )
}
