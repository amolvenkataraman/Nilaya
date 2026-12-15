// SPDX-License-Identifier: MIT
// /bookmarks: every bookmark, newest first, or those with one tag (?tag=, from the sidebar or a tag on a row); "Add"
// in the top bar (or ?add=1, the palette's "New bookmark") opens the form; each row deletes after asking. Built from
// the SDK's page chrome (AppPage) and UI kit, with the app's own classes (bookmarks.css) for the little they lack.
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { fmtDate } from '@nilaya/sdk'
import {
  AppPage,
  Button,
  Confirm,
  cardClass,
  chipClass,
  EmptyState,
  Icon,
  ItemRow,
  PageHead,
  pageClass,
  QueryView,
  SIDE_EMPTY,
  SideItem,
  SideSection,
} from '@nilaya/sdk/ui'
import { AddDialog } from './AddDialog'
import { type Bookmark, host, linkProps, tagCounts, useBookmarks, useDeleteBookmark, useNewTab } from './api'

const tagLink = (tag: string) => `/bookmarks?tag=${encodeURIComponent(tag)}`

export default function BookmarksPage() {
  const [params, setParams] = useSearchParams()
  const tag = params.get('tag')
  const all = useBookmarks()
  const [newTab] = useNewTab()
  const remove = useDeleteBookmark()
  const [deleting, setDeleting] = useState<Bookmark | null>(null)
  const setAdding = (on: boolean) =>
    setParams((p) => {
      if (on) p.set('add', '1')
      else p.delete('add')
      return p
    })
  const rows = (all.data ?? []).filter((b) => !tag || b.tags.includes(tag))

  return (
    <AppPage
      toolbar={
        <Button variant="primary" size="sm" onClick={() => setAdding(true)}>
          <Icon name="plus" size={16} />
          Add
        </Button>
      }
      sidebar={<Tags all={all.data ?? []} tag={tag} />}
    >
      <div className={pageClass()}>
        <PageHead
          title={tag ? `Tagged ${tag}` : 'All bookmarks'}
          sub={all.data && `${rows.length} ${rows.length === 1 ? 'bookmark' : 'bookmarks'}`}
        />
        <QueryView
          query={all}
          isEmpty={(d) => d.length === 0}
          empty={
            <EmptyState icon="link" action={<Button onClick={() => setAdding(true)}>Add a bookmark</Button>}>
              No bookmarks yet.
            </EmptyState>
          }
        >
          {() =>
            rows.length ? (
              <div className={cardClass}>
                {rows.map((b) => (
                  <ItemRow
                    key={b.id}
                    icon="link"
                    title={
                      <a className="bookmarks-title" {...linkProps(b, newTab)}>
                        {b.title}
                      </a>
                    }
                    sub={<span className="bookmarks-host">{host(b.url)}</span>}
                    meta={
                      <>
                        {b.tags.map((t) => (
                          <Link key={t} to={tagLink(t)} className={chipClass({ size: 'sm', interactive: true })}>
                            {t}
                          </Link>
                        ))}
                        <span>{fmtDate(new Date(b.created_at), { day: 'numeric', month: 'short', year: 'numeric' })}</span>
                      </>
                    }
                    actions={
                      <Button variant="ghost" size="sm" icon aria-label={`Delete ${b.title}`} title="Delete" onClick={() => setDeleting(b)}>
                        <Icon name="trash" />
                      </Button>
                    }
                  >
                    {b.note && <p className="bookmarks-note">{b.note}</p>}
                  </ItemRow>
                ))}
              </div>
            ) : (
              <EmptyState icon="tag">Nothing is tagged {tag}.</EmptyState>
            )
          }
        </QueryView>
      </div>
      <AddDialog open={params.has('add')} onClose={() => setAdding(false)} tag={tag} />
      <Confirm
        open={!!deleting}
        title="Delete this bookmark?"
        body={deleting?.title}
        onConfirm={() => deleting && remove.mutate(deleting.id)}
        onClose={() => setDeleting(null)}
      />
    </AppPage>
  )
}

/** The sidebar: all bookmarks, then each tag with its count. */
function Tags({ all, tag }: { all: Bookmark[]; tag: string | null }) {
  const tags = tagCounts(all)
  return (
    <>
      <SideSection>
        <SideItem icon="link" label="All bookmarks" count={all.length} active={!tag} to="/bookmarks" />
      </SideSection>
      <SideSection title="Tags">
        {tags.length ? (
          tags.map(([t, n]) => <SideItem key={t} icon="tag" label={t} count={n} active={t === tag} to={tagLink(t)} />)
        ) : (
          <div className={SIDE_EMPTY}>No tags yet</div>
        )}
      </SideSection>
    </>
  )
}
