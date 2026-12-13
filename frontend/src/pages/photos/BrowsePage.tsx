// Photos › Browse (/photos/browse): everything found in or read from your photos, a tab each. People first (your
// people, PeopleTab; while this server looks for faces, or you have people from before), then every city, country,
// camera and detected object with its photo count, filterable; a row opens the timeline filtered to it. The lists
// are the same cached queries the filters drawer uses (browseQuery).
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { Icon } from '../../components/Icon'
import { pageClass, PageHead, QueryView, SkeletonRows } from '../../components/ui'
import { cn } from '../../lib/cn'
import { usePeople } from './people'
import { PeopleTab } from './PeopleTab'
import { browseQuery } from './queries'
import { n } from './statsData'
import { useParamSetter } from './useParamSetter'
import { placeText } from '../../lib/format'

const PEOPLE_TAB = { id: 'people', label: 'People', icon: 'users' } as const
const LISTS = [
  { id: 'cities', label: 'Cities', icon: 'pin', param: 'city' },
  { id: 'countries', label: 'Countries', icon: 'globe', param: 'country' },
  { id: 'cameras', label: 'Cameras', icon: 'camera', param: 'camera' },
  { id: 'objects', label: 'Objects', icon: 'tag', param: 'objects' },
] as const

export function BrowsePage() {
  const [params, setParam] = useParamSetter()
  const people = usePeople().data
  // Faces are looked for on this server: People first, and opened by default. Taken as so until the list says, as
  // it usually does. Without, the tab stays only for people found before.
  const faces = !people?.unavailable
  const tabs = faces || people?.people.length ? [PEOPLE_TAB, ...LISTS] : LISTS
  const tab = [PEOPLE_TAB, ...LISTS].find((t) => t.id === params.get('tab')) ?? (faces ? PEOPLE_TAB : LISTS[0])
  const [filter, setFilter] = useState('')
  const list = tab.id === 'people' ? null : tab
  const q = useQuery({ ...browseQuery(list?.id ?? 'cities'), enabled: !!list })
  const needle = filter.trim().toLowerCase()
  const items = useMemo(() => (q.data ?? []).filter((i) => !needle || i.display.toLowerCase().includes(needle)), [q.data, needle])
  const max = useMemo(() => Math.max(1, ...(q.data ?? []).map((i) => i.count)), [q.data])
  const search = (
    <label className="flex h-9 w-full max-w-[28rem] min-w-0 items-center gap-2 rounded-sm border border-border bg-surface px-3 text-muted focus-within:border-accent focus-within:text-fg">
      <Icon name="search" size={14} />
      <input
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        placeholder={`Filter ${tab.label.toLowerCase()}`}
        aria-label={`Filter ${tab.label.toLowerCase()}`}
        className="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none"
      />
      {list && q.data && <span className="text-xs text-muted tabular-nums">{items.length}</span>}
    </label>
  )
  return (
    <div className={pageClass(true)}>
      <PageHead title="Browse" sub="Find photos by who's in them, place, camera or what's in them." className="mb-4" />
      <div className="mb-4 flex gap-1 overflow-x-auto border-b border-border" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={t.id === tab.id}
            onClick={() => {
              setFilter('')
              setParam('tab', t.id)
            }}
            className={cn(
              '-mb-px inline-flex h-9 items-center gap-1.5 border-0 border-b-2 bg-transparent px-2.5 text-sm font-medium whitespace-nowrap hover:text-fg',
              t.id === tab.id ? 'border-accent text-fg' : 'border-transparent text-muted',
            )}
          >
            <Icon name={t.icon} size={14} />
            {t.label}
          </button>
        ))}
      </div>
      {!list ? (
        <PeopleTab filter={needle} search={search} />
      ) : (
        <>
          <div className="mb-3">{search}</div>
          <QueryView
            query={q}
            skeleton={<SkeletonRows rows={8} />}
            isEmpty={() => !items.length}
            empty={
              <div className="p-4 text-sm text-muted">
                {needle ? 'No matches.' : list.id === 'objects' ? 'No objects detected yet.' : 'Nothing here yet.'}
              </div>
            }
          >
            {() => (
              <ul className="grid gap-px rounded-md border border-border bg-surface p-1">
                {items.map((i) => {
                  const to = `/photos?${new URLSearchParams(list.id === 'cities' && i.country ? { city: i.value, country: i.country } : { [list.param]: i.value })}`
                  return (
                    <li key={i.value + (i.country ?? '')}>
                      <Link
                        to={to}
                        className="flex h-[2.375rem] items-center gap-3 rounded-sm px-3 text-sm text-fg hover:bg-hover hover:no-underline [&>svg]:shrink-0 [&>svg]:text-muted"
                      >
                        <Icon name={list.icon} size={15} />
                        <span className="min-w-0 flex-1 truncate">{placeText(i.display)}</span>
                        <span className="h-1.5 w-32 flex-none overflow-hidden rounded-[3px] bg-surface-2 max-md:hidden" aria-hidden="true">
                          <span className="block h-full rounded-[3px] bg-accent" style={{ width: `${(i.count / max) * 100}%` }} />
                        </span>
                        <span className="min-w-14 text-right text-sm text-muted tabular-nums">{n(i.count)}</span>
                      </Link>
                    </li>
                  )
                })}
              </ul>
            )}
          </QueryView>
        </>
      )}
    </div>
  )
}
