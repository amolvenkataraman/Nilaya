// SPDX-License-Identifier: MIT
// Bookmarks in the command palette: while you type, those whose title, address or a tag matches, opening the link
// (as Settings › Bookmarks says). The list is fetched the first time something is typed, then shared with the page.
import { useQuery } from '@tanstack/react-query'
import type { PaletteEntry, PaletteResults } from '@nilaya/sdk'
import { bookmarksQuery, host, matching, openBookmark, useNewTab } from './api'

export default function usePaletteSearch(q: string): PaletteResults {
  const all = useQuery({ ...bookmarksQuery, enabled: q.length > 0 })
  const [newTab] = useNewTab()
  if (!q) return {}
  const found = matching(all.data ?? [], q)
    .slice(0, 8)
    .map(
      (b): PaletteEntry => ({
        id: `bookmark-${b.id}`,
        group: 'Bookmarks',
        label: b.title,
        icon: 'link',
        hint: b.tags.length ? b.tags.join(' · ') : host(b.url),
        run: () => openBookmark(b, newTab),
      }),
    )
  return { found, busy: all.isFetching && !all.data }
}
