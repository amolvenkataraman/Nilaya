// Faces in grids to pick from (a person's faces to check, the faces you hid): a bar over them says what picking
// does, or what's picked with the actions for it (`actions` gets the picked ids and a way to clear them).
import { type ReactNode, useState } from 'react'
import { Icon } from '../../components/Icon'
import { Button } from '../../components/ui'
import { cn } from '../../lib/cn'
import { fmtDate } from '../../lib/dates'
import { plural } from '../../lib/format'
import { FaceThumb } from './FaceThumb'
import type { Face } from './people'
import { peopleHeading } from './PersonTile'
import { pulse } from './skeleton'

const grid = 'grid grid-cols-[repeat(auto-fill,minmax(6.5rem,1fr))] gap-2 max-md:grid-cols-4 max-md:gap-1.5'

export type FaceGroup<F extends Face> = { key: string; title?: string; faces: F[]; dim?: boolean }

export function FacePicker<F extends Face & { date_taken?: string | null }>({
  groups,
  hint,
  idle,
  actions,
}: {
  groups: FaceGroup<F>[]
  /** What picking faces is for, while none are. */
  hint: string
  /** Shown next to the hint while nothing is picked. */
  idle?: ReactNode
  actions: (ids: number[], clear: () => void) => ReactNode
}) {
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const clear = () => setPicked(new Set())
  const toggle = (id: number) =>
    setPicked((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
        <span className="flex-1">{picked.size ? `${plural(picked.size, 'face')} picked` : hint}</span>
        {picked.size > 0 ? (
          <>
            {actions([...picked], clear)}
            <Button size="sm" variant="ghost" onClick={clear}>
              Clear
            </Button>
          </>
        ) : (
          idle
        )}
      </div>
      {groups.map(
        (g) =>
          g.faces.length > 0 && (
            <section key={g.key}>
              {g.title && (
                <h2 className={peopleHeading}>
                  {g.title} <span className="font-normal tabular-nums">{g.faces.length}</span>
                </h2>
              )}
              <div className={grid}>
                {g.faces.map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    className={cn(
                      'relative cursor-pointer rounded-md border-0 bg-transparent p-0 outline-offset-2',
                      picked.has(f.id) && 'outline-2 outline-accent outline-solid',
                    )}
                    aria-pressed={picked.has(f.id)}
                    onClick={() => toggle(f.id)}
                    title={f.date_taken ? fmtDate(new Date(f.date_taken), { dateStyle: 'medium' }) : undefined}
                  >
                    <FaceThumb
                      src={f.thumb_url}
                      box={f.box}
                      aspect={f.aspect}
                      className={cn('aspect-square w-full rounded-md', g.dim && 'opacity-45 grayscale')}
                    />
                    {picked.has(f.id) && (
                      <span className="absolute top-1 right-1 grid size-5 place-items-center rounded-full bg-accent text-white">
                        <Icon name="check" size={12} />
                      </span>
                    )}
                  </button>
                ))}
              </div>
            </section>
          ),
      )}
    </div>
  )
}

/** Placeholder tiles while faces load. */
export function FacePickerSkeleton() {
  return (
    <div className={grid}>
      {Array.from({ length: 12 }, (_, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: placeholders have no identity
        <span key={i} className={cn(pulse, 'aspect-square rounded-md')} />
      ))}
    </div>
  )
}
