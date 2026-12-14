// SPDX-License-Identifier: MIT
// The bookmarks API (/api/v3/bookmarks/, ../../api.py) through the SDK's client, which signs requests in (session and
// CSRF) and sends a signed-out person to the sign-in page. One query, every bookmark, shared by the page, Home's card
// and the palette's search; tags and filters are worked out from it here.
import { queryOptions, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { del, get, post, safeHref, usePref } from '@nilaya/sdk'

/** A bookmark as the API sends it (api.py BookmarkOut). */
export interface Bookmark {
  id: string
  title: string
  url: string
  note: string
  tags: string[]
  created_at: string
}
export interface NewBookmark {
  url: string
  title: string
  note: string
  tags: string[]
}

export const bookmarksQuery = queryOptions({
  queryKey: ['bookmarks'],
  queryFn: ({ signal }) => get<Bookmark[]>('bookmarks/', undefined, signal),
})
export const useBookmarks = () => useQuery(bookmarksQuery)

export function useAddBookmark() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (b: NewBookmark) => post<Bookmark>('bookmarks/', b),
    onSuccess: () => qc.invalidateQueries({ queryKey: bookmarksQuery.queryKey }),
  })
}

export function useDeleteBookmark() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => del(`bookmarks/${id}`),
    onSuccess: (_, id) => qc.setQueryData(bookmarksQuery.queryKey, (rows) => rows?.filter((b) => b.id !== id)),
  })
}

/** Every tag with how many bookmarks have it, by name. */
export function tagCounts(rows: Bookmark[]): [tag: string, count: number][] {
  const counts = new Map<string, number>()
  for (const b of rows) for (const t of b.tags) counts.set(t, (counts.get(t) ?? 0) + 1)
  return [...counts].sort(([a], [b]) => a.localeCompare(b))
}

/** The bookmarks whose title, address or a tag holds `q` (any case). */
export function matching(rows: Bookmark[], q: string): Bookmark[] {
  const s = q.toLowerCase()
  return rows.filter((b) => b.title.toLowerCase().includes(s) || b.url.toLowerCase().includes(s) || b.tags.some((t) => t.includes(s)))
}

/** Tags as typed: words split by spaces or commas, lower case, each once. */
export function parseTags(text: string): string[] {
  const words = text.toLowerCase().split(/[\s,]+/)
  return [...new Set(words.filter(Boolean))]
}

/** "Open links in a new tab" (Settings › Bookmarks): per device, in this browser's storage, like the shell's own
 *  per-device choices (the theme, a collapsed sidebar). */
export const useNewTab = () => usePref('bookmarks.newTab', true)

/** A bookmark's link: its address (http or https only, as the API keeps them) and, per the setting, a new tab. */
export const linkProps = (b: Bookmark, newTab: boolean) => ({
  href: safeHref(b.url) ?? undefined,
  ...(newTab && { target: '_blank', rel: 'noopener noreferrer' }),
})

/** Opens a bookmark from code (the palette), as its link would. */
export function openBookmark(b: Bookmark, newTab: boolean) {
  const href = safeHref(b.url)
  if (!href) return
  if (newTab) window.open(href, '_blank', 'noopener,noreferrer')
  else window.location.assign(href)
}

/** The address's host ("example.com"), or the address when it doesn't parse. */
export function host(url: string): string {
  try {
    return new URL(url).host
  } catch {
    return url
  }
}
