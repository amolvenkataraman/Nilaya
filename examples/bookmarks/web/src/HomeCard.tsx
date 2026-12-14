// SPDX-License-Identifier: MIT
// Home › Bookmarks: the five newest, each opening its page (in a new tab or this one, as Settings › Bookmarks says).
import { Link } from 'react-router'
import { CardCount, CardLink, DashCard, Icon, QueryView, SkeletonRows } from '@nilaya/sdk/ui'
import { host, linkProps, useBookmarks, useNewTab } from './api'

export default function HomeCard() {
  const all = useBookmarks()
  const [newTab] = useNewTab()
  return (
    <DashCard
      title="Bookmarks"
      icon="link"
      titleId="bookmarks-card-h"
      actions={
        <>
          {!!all.data?.length && <CardCount>{all.data.length}</CardCount>}
          <span className="bookmarks-grow" />
          <CardLink to="/bookmarks">Bookmarks</CardLink>
        </>
      }
    >
      <div className="bookmarks-card">
        <QueryView
          query={all}
          skeleton={<SkeletonRows rows={3} />}
          isEmpty={(d) => d.length === 0}
          empty={
            <p className="bookmarks-empty">
              No bookmarks yet. <Link to="/bookmarks?add=1">Add one</Link>
            </p>
          }
        >
          {(rows) =>
            rows.slice(0, 5).map((b) => (
              <a key={b.id} className="bookmarks-card-row" {...linkProps(b, newTab)}>
                <Icon name="link" size={14} />
                <span className="bookmarks-card-title">{b.title}</span>
                <span className="bookmarks-host">{host(b.url)}</span>
              </a>
            ))
          }
        </QueryView>
      </div>
    </DashCard>
  )
}
