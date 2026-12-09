// The Screenshots page's top bar, laid out like the photo grids': the search box (the names files arrived with,
// apps, devices), Filters (device, app, dates, recordings, order; the photo filters' drawer), Select and the
// thumbnail size. Search and filters live in the URL, so the page reads them from there.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { Icon } from '../../../components/Icon'
import { Field, FieldGroup, FieldRow, Input, Select, Switch } from '../../../components/ui'
import { choice, FilterButton, FilterDrawer } from '../Filters'
import type { Zoom } from '../PhotoStream'
import { SearchBox, type SearchScope } from '../Search'
import { SelectToggle, ZoomSwitch } from '../ToolbarControls'
import { readShotFilters, SHOT_FILTERS, type ShotFilters, shotSummaryQuery } from './api'
import { shotSelection } from './ShotsBar'

const PATH = '/photos/screenshots'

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
  placeholder: 'Search names, apps, devices…',
  label: 'Search screenshots',
  title: 'The name a file arrived with, its app or its device ( / to focus, Esc to clear)',
}

/** A laptop for a computer's screenshots (by its folder's name), else a phone. */
export const deviceIcon = (name: string) => (/pc|laptop|mac|desktop|windows|linux/i.test(name) ? 'laptop' : 'smartphone')

export function ShotsTopbar({ zoom, setZoom }: { zoom: Zoom; setZoom: (z: Zoom) => void }) {
  const [params] = useSearchParams()
  return (
    <>
      <SearchBox scope={shotSearch} />
      <FilterButton count={SHOT_FILTERS.filter((k) => params.get(k)).length} drawer={(close) => <ShotFiltersDrawer onClose={close} />} />
      <SelectToggle selection={shotSelection} noun="screenshots" />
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
      <FieldGroup label="Device">
        <div className="flex flex-wrap gap-1">
          {(s?.devices ?? []).map((d) => {
            const on = f.device === d.name
            return (
              <button key={d.name} type="button" className={choice(on)} aria-pressed={on} onClick={() => set('device', on ? '' : d.name)}>
                <Icon name={deviceIcon(d.name)} size={12} />
                {d.name} <span className="text-muted">{d.count}</span>
              </button>
            )
          })}
        </div>
      </FieldGroup>
      <Field label="App">
        <Select value={f.app} onChange={(e) => set('app', e.target.value)}>
          <option value="">Any app</option>
          {(s?.apps ?? []).map((a) => (
            <option key={a.name} value={a.name}>
              {a.name} · {a.count}
            </option>
          ))}
        </Select>
      </Field>
      <p className="text-xs text-muted">The names files arrived with, apps and devices can also be searched in the box at the top.</p>
    </FilterDrawer>
  )
}
