// Contacts' pieces other apps use too (through its exports, app.ts): the small name search and avatar URLs. Their
// own module, loaded with the app's definition, so another app's page doesn't load all of api.ts for them.
import { useQuery } from '@tanstack/react-query'
import { apiUrl, type ContactBrief, get } from '@nilaya/sdk'

export const contactKeys = {
  all: ['contacts'] as const,
  list: (params: Record<string, unknown>) => ['contacts', 'list', params] as const,
  person: (id: string) => ['contacts', 'person', id] as const,
  duplicates: ['contacts', 'duplicates'] as const,
  stats: ['contacts', 'stats'] as const,
  tags: ['contacts', 'tags'] as const,
  meta: ['contacts', 'meta'] as const,
}

// Cache-busting for photos: the avatar URL is cached for 5 minutes, so a fresh upload gets a new query string.
const avatarVersion = new Map<string, number>()
export const avatarSrc = (p: { id: string; has_avatar: boolean }) =>
  p.has_avatar ? apiUrl(`contacts/${p.id}/avatar`, { v: avatarVersion.get(p.id) }) : null
/** After a new avatar is uploaded: its URL changes, so browsers fetch it again. */
export const bumpAvatar = (id: string) => avatarVersion.set(id, Date.now())

/** Small name search, the one every app uses (relationships, calendar attendees, photo people). */
export const usePeopleSearch = (q: string) =>
  useQuery({
    queryKey: contactKeys.list({ q, filter: undefined, tag: undefined, sort: 'name' }),
    queryFn: ({ signal }) => get<{ items: ContactBrief[] }>('contacts/', { q, sort: 'name', limit: 8 }, signal),
    enabled: q.length >= 2,
    staleTime: 60_000,
  })
