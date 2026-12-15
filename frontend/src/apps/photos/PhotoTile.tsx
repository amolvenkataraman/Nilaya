// A photo's tile in a justified grid: the thumbnail fading in once loaded, the hover shade, the accent tint while
// picked and a video's length. The photo stream's Thumb adds selection, labels and badges on top (children); a
// shared album's public page uses it as it is. Its own small module, so the public page doesn't load the stream.
import { type ButtonHTMLAttributes, type ReactNode, useState } from 'react'
import { cn, fmtDuration, type Photo, safeHref } from '@nilaya/sdk'
import { Icon } from '@nilaya/sdk/ui'
import { pickedImg, tileBg, tileShade } from './TilePick'

/** Shared by the video length badge here and on Superlatives thumbnails. */
export const videoBadge =
  'absolute top-1.5 right-1.5 inline-flex items-center gap-1 rounded-full bg-[rgba(0,0,0,0.55)] px-1.5 py-px text-2xs font-semibold text-white tabular-nums [&_svg]:fill-current [&_svg]:stroke-none'

/** The label in a tile's bottom-left corner (time, size, …), shared with Screenshots' tiles (each sets its width). */
export const tileText =
  'absolute bottom-1.5 left-1.5 z-1 truncate rounded-[3px] bg-[rgba(0,0,0,0.55)] px-1.25 text-3xs leading-normal text-white tabular-nums'

export function PhotoTile({
  photo,
  width,
  height,
  picked = false,
  children,
  ...button
}: {
  photo: Photo
  width: number
  height: number
  picked?: boolean
  /** Drawn over the thumbnail: the select circle, badges, a label. */
  children?: ReactNode
} & Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children' | 'className' | 'style' | 'type'>) {
  const src = safeHref(photo.thumb_url)
  const [loaded, setLoaded] = useState(false)
  return (
    <button
      type="button"
      className={cn(
        'group/tile relative flex-none cursor-zoom-in overflow-hidden rounded-none border-0 p-0',
        'focus-visible:z-1 focus-visible:rounded-none focus-visible:outline-3 focus-visible:-outline-offset-3 focus-visible:outline-accent',
        tileShade,
        tileBg(picked),
      )}
      style={{ width, height }}
      {...button}
    >
      {src && (
        <img
          src={src}
          alt=""
          loading="lazy"
          decoding="async"
          width={width}
          height={height}
          onLoad={() => setLoaded(true)}
          draggable={false}
          className={cn(
            'size-full object-cover [transition:opacity_0.25s_ease,transform_0.25s_var(--ease)]',
            loaded ? 'opacity-100' : 'opacity-0',
            picked && pickedImg,
          )}
        />
      )}
      {children}
      {photo.video && (
        <span className={videoBadge}>
          <Icon name="play" size={10} />
          {fmtDuration(photo.duration_s)}
        </span>
      )}
    </button>
  )
}
