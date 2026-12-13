// One face as a square picture, cut on the fly from a picture the browser has anyway (the photo's thumbnail in
// grids, the photo itself in the viewer's info panel; a video's face from the frame it was found in, which the
// server reads from the video when asked): nothing extra is stored. The caller sizes it. PersonFace is a person's
// cover face, or a placeholder until they have one.
import { Icon } from '../../components/Icon'
import { safeHref } from '../../lib/api'
import { cn } from '../../lib/cn'
import { faceCrop } from './faceCrop'
import type { PhotoPerson } from './people'

export function FaceThumb({
  src,
  box,
  aspect,
  className,
  lazy = true,
}: {
  src: string
  /** x, y, w, h in 1/10000ths of the picture. */
  box: readonly number[]
  /** The picture's width / height. */
  aspect: number
  /** Size and shape (e.g. "size-24 rounded-full"). */
  className?: string
  lazy?: boolean
}) {
  const href = safeHref(src)
  return (
    <span className={cn('relative block flex-none overflow-hidden bg-surface-2', className)}>
      {href && (
        <img
          src={href}
          alt=""
          loading={lazy ? 'lazy' : undefined}
          decoding="async"
          className="absolute max-w-none"
          style={faceCrop(box, aspect)}
        />
      )}
    </span>
  )
}

/** A person's cover face (outlined), or a person icon on the empty tone until they have one. `className` sizes and
 *  shapes both (e.g. "size-20 rounded-full"). */
export function PersonFace({
  person,
  className,
  iconSize = 28,
  lazy,
}: {
  person: Pick<PhotoPerson, 'cover'>
  className?: string
  iconSize?: number
  lazy?: boolean
}) {
  const c = person.cover
  return c ? (
    <FaceThumb src={c.thumb_url} box={c.box} aspect={c.aspect} lazy={lazy} className={cn('border border-border', className)} />
  ) : (
    <span className={cn('grid flex-none place-items-center bg-surface-2 text-muted', className)}>
      <Icon name="user" size={iconSize} />
    </span>
  )
}
