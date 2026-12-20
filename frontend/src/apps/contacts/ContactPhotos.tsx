// A contact's photos: when the contact is linked to one of your people in Photos › Browse › People, their latest photos
// and a link to all of them (Photos' useContactPhotos, its exports). Nothing (and no extra request) for contacts that
// aren't linked, or while Photos is off (PersonPane leaves it out then: photos.contacts is off).
import { Link } from 'react-router'
import { plural, safeHref, useExport } from '@nilaya/sdk'
import { SectionLabel } from './SectionLabel'

const SHOWN = 8

const noPhotos = () => ({ person: undefined, photos: [] })

export function ContactPhotos({ contactId }: { contactId: string }) {
  const { person, photos } = (useExport('photos', 'useContactPhotos') ?? noPhotos)(contactId, SHOWN)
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
        {photos.map((ph) => (
          <Link key={ph.id} to={`${to}?photo=${ph.id}`} className="block aspect-square overflow-hidden rounded-sm bg-surface-2">
            <img src={safeHref(ph.thumb_url) ?? undefined} alt="" loading="lazy" decoding="async" className="size-full object-cover" />
          </Link>
        ))}
      </div>
    </div>
  )
}
