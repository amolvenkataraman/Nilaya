// A contact's photos: when the contact is linked to one of your people in Photos › People, their latest photos
// and a link to all of them. Nothing (and no extra request) for contacts that aren't linked or with faces off.
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { safeHref, get } from '../../lib/api'
import { plural } from '../../lib/format'
import type { PhotoPage } from '../../lib/types'
import { peopleQuery } from '../photos/people'
import { SectionLabel } from './SectionLabel'

const SHOWN = 8

export function ContactPhotos({ contactId }: { contactId: string }) {
  const person = useQuery(peopleQuery).data?.people.find((p) => p.contact_id === contactId)
  const photos = useQuery({
    queryKey: ['photos', 'person', person?.id, 'latest'],
    queryFn: ({ signal }) => get<PhotoPage>(`photos/people/${person?.id}/photos`, { limit: SHOWN }, signal),
    enabled: !!person,
    staleTime: 5 * 60_000,
  }).data
  if (!person) return null
  const to = `/photos/people/${person.id}`
  return (
    <div className="grid gap-2">
      <SectionLabel className="items-center">
        Photos
        <span className="flex-1" />
        <Link to={to} className="font-normal">
          All {plural(person.photos, 'photo')}
        </Link>
      </SectionLabel>
      <div className="grid grid-cols-4 gap-1">
        {(photos?.items ?? []).map((ph) => (
          <Link key={ph.id} to={`${to}?photo=${ph.id}`} className="block aspect-square overflow-hidden rounded-sm bg-surface-2">
            <img src={safeHref(ph.thumb_url) ?? undefined} alt="" loading="lazy" decoding="async" className="size-full object-cover" />
          </Link>
        ))}
      </div>
    </div>
  )
}
