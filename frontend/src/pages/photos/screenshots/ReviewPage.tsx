// Photos › Screenshots › Review (/photos/screenshots/review): photos that may be screenshots (a medium signal at
// ingest, e.g. a screen-sized PNG with no EXIF, or what the "Find screenshots" job listed). Each is still a photo
// until the user says otherwise: "Screenshot" moves it to the screenshot library its photo library sends
// screenshots to, "Photo" keeps it and takes it off the list for good. Nothing moves on its own, and photo libraries
// that send their screenshots nowhere are never listed.
import { type QueryClient, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { Icon } from '../../../components/Icon'
import { Button, EmptyState, pageClass, PageHead, QueryView, SkeletonRows } from '../../../components/ui'
import { safeHref } from '../../../lib/api'
import { fmtDate } from '../../../lib/dates'
import { videoBadge } from '../PhotoStream'
import { fmtDuration } from '../../../lib/format'
import { type Candidate, keepAsPhotos, moveToScreenshots, reviewQuery } from './api'

const REASONS: Record<string, string> = {
  'screen-sized png': 'A PNG the size of a screen',
  'tall png': 'A very tall PNG',
  name: 'Named like a screenshot or recording',
  folder: 'In a Screenshots folder',
  'android exif': 'Android screenshot EXIF',
}

function Card({ c, busy, onMove, onKeep }: { c: Candidate; busy: boolean; onMove: () => void; onKeep: () => void }) {
  const src = safeHref(c.thumb_url)
  const when = c.date_taken ? new Date(c.date_taken) : null
  return (
    <li className="grid content-start gap-1.5 rounded-md border border-border bg-surface p-2">
      <Link
        to={`/photos?photo=${c.id}`}
        className="relative block aspect-[3/4] overflow-hidden rounded-sm bg-surface-2"
        title="Open in Photos"
      >
        {src && <img src={src} alt="" loading="lazy" className="size-full object-cover object-top" />}
        {c.video && (
          <span className={videoBadge}>
            <Icon name="play" size={10} />
            {fmtDuration(c.duration_s)}
          </span>
        )}
      </Link>
      <div className="min-w-0 text-xs">
        <div className="truncate font-medium">{REASONS[c.reason] ?? c.reason}</div>
        <div className="truncate text-muted">
          {[when && fmtDate(when, { dateStyle: 'medium' }), c.width && c.height ? `${c.width}×${c.height}` : '']
            .filter(Boolean)
            .join(' · ')}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-1">
        <Button size="sm" variant="primary" disabled={busy} onClick={onMove}>
          Screenshot
        </Button>
        <Button size="sm" disabled={busy} onClick={onKeep}>
          Photo
        </Button>
      </div>
    </li>
  )
}

export function ReviewPage() {
  const qc = useQueryClient()
  const q = useQuery(reviewQuery)
  const [busy, setBusy] = useState(false)
  const run = (fn: (qc: QueryClient, ids: string[]) => Promise<unknown>, ids: string[]) => {
    setBusy(true)
    fn(qc, ids).finally(() => setBusy(false))
  }
  const all = q.data?.map((c) => c.id) ?? []
  return (
    <div className={pageClass()}>
      <PageHead
        title="Might be screenshots"
        back="/photos/screenshots"
        sub="Photos with some signs of a screenshot. Screenshot moves one to the screenshot library its library sends them to; Photo keeps it where it is."
      >
        {all.length > 1 && (
          <>
            <Button size="sm" disabled={busy} onClick={() => run(moveToScreenshots, all)}>
              <Icon name="smartphone" size={14} />
              All are screenshots
            </Button>
            <Button size="sm" disabled={busy} onClick={() => run(keepAsPhotos, all)}>
              <Icon name="photo" size={14} />
              Keep all as photos
            </Button>
          </>
        )}
      </PageHead>
      <QueryView
        query={q}
        skeleton={<SkeletonRows rows={3} />}
        isEmpty={(d) => d.length === 0}
        empty={
          <EmptyState icon="check" className="mt-12">
            Nothing to review. Maintenance › "Find screenshots in photo libraries" can look through what's already in the libraries that
            send their screenshots somewhere (set in <Link to="/photos/libraries">Libraries</Link>).
          </EmptyState>
        }
      >
        {(list) => (
          <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(10rem,1fr))] gap-3 p-0">
            {list.map((c) => (
              <Card key={c.id} c={c} busy={busy} onMove={() => run(moveToScreenshots, [c.id])} onKeep={() => run(keepAsPhotos, [c.id])} />
            ))}
          </ul>
        )}
      </QueryView>
    </div>
  )
}
