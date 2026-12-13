// One face as a square picture, cut on the fly from a picture the browser has anyway (the photo's thumbnail in
// grids, the photo itself in the viewer's info panel; a video's face from the frame it was found in, which the
// server reads from the video when asked): nothing extra is stored. The caller sizes it.
import { safeHref } from '../../lib/api'
import { cn } from '../../lib/cn'
import { faceCrop } from './faceCrop'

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
