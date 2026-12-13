// "Same person?": two of your people whose faces are alike (photos/people.py suggestions), side by side; on a
// person's page (`of`), only the other one. Yes merges them (into the named one, else the one with more faces); No
// is remembered and they're never asked about again.
import { Link } from 'react-router'
import { Button } from '../../components/ui'
import { cn } from '../../lib/cn'
import { plural } from '../../lib/format'
import { FaceThumb } from './FaceThumb'
import { Icon } from '../../components/Icon'
import { keeper, type PhotoPerson, personName, type SamePerson, useMergePeople, useNotSame } from './people'

export function SamePeople({
  pairs,
  people,
  of,
  onMerged,
}: {
  pairs: SamePerson[]
  people: PhotoPerson[]
  /** A person's page: their pairs, showing the other one. */
  of?: number
  onMerged?: (kept: PhotoPerson) => void
}) {
  const merge = useMergePeople()
  const no = useNotSame()
  const byId = new Map(people.map((p) => [p.id, p]))
  const shown = pairs.flatMap((s) => {
    const a = byId.get(s.a)
    const b = byId.get(s.b)
    return a && b && (of === undefined || of === a.id || of === b.id) ? [[a, b] as const] : []
  })
  if (!shown.length) return null
  const busy = merge.isPending || no.isPending
  return (
    <section className="mb-5" aria-label="Same person?">
      <h2 className="mb-2 text-xs font-semibold text-muted">
        Same person? <span className="font-normal tabular-nums">{shown.length}</span>
      </h2>
      <div className="flex snap-x gap-2 overflow-x-auto pb-1">
        {shown.map(([a, b]) => (
          <div
            key={`${a.id}-${b.id}`}
            className={cn('grid flex-none snap-start gap-2 rounded-md border border-border bg-surface p-2.5', of ? 'w-40' : 'w-60')}
          >
            <div className={cn('grid gap-2', !of && 'grid-cols-2')}>
              {[a, b]
                .filter((p) => p.id !== of)
                .map((p) => (
                  <Link
                    key={p.id}
                    to={`/photos/people/${p.id}`}
                    className="grid min-w-0 justify-items-center gap-0.5 text-center text-fg no-underline"
                    title={`Open ${personName(p)}`}
                  >
                    {p.cover ? (
                      <FaceThumb
                        src={p.cover.thumb_url}
                        box={p.cover.box}
                        aspect={p.cover.aspect}
                        className="size-20 rounded-full border border-border"
                      />
                    ) : (
                      <span className="grid size-20 place-items-center rounded-full bg-surface-2 text-muted">
                        <Icon name="user" size={24} />
                      </span>
                    )}
                    <span className={cn('w-full truncate text-sm font-semibold', !p.name && 'font-normal text-muted')}>
                      {p.name || 'Unnamed'}
                    </span>
                    <span className="text-xs text-muted tabular-nums">{plural(p.photos, 'photo')}</span>
                  </Link>
                ))}
            </div>
            <div className="flex gap-1.5">
              <Button
                size="sm"
                variant="primary"
                className="flex-1"
                disabled={busy}
                onClick={() => {
                  const into = keeper([a, b])
                  merge.mutate({ into: into.id, people: [into === a ? b.id : a.id] }, { onSuccess: onMerged })
                }}
              >
                Yes, merge
              </Button>
              <Button size="sm" className="flex-1" disabled={busy} onClick={() => no.mutate({ a: a.id, b: b.id })}>
                No
              </Button>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
