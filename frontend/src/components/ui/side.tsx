// An app's sidebar rows and sections (the sidebar AppPage shows): nav items with an icon or colour dot and a count,
// titled sections, and the row classes for pages that build their own rows.
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { cn } from '../../lib/cn'
import { Icon, type IconName } from '../Icon'
import { Dot } from './chip'

/** Sidebar row styles, for pages that build their own rows (a link, a calendar toggle). `side-item` and `side-count`
 *  stay on the elements as hooks: pages target them to make room for a row action or hide the count on hover. */
/** active: the current page · muted: a secondary row in grey (an action under a list rather than an item of it). */
export function sideItemClass(state: 'active' | 'muted' | false = false, className?: string): string {
  return cn(
    'side-item flex h-8 w-full min-w-0 items-center gap-2.5 rounded-sm border-0 px-2 text-left text-sm no-underline hover:no-underline [&>svg]:flex-none',
    state === 'active'
      ? 'bg-accent-soft font-medium text-accent [&>svg]:text-accent'
      : cn('bg-transparent hover:bg-hover [&>svg]:text-muted', state === 'muted' ? 'text-muted' : 'text-fg'),
    className,
  )
}
// Space only between consecutive sections (not after a mini calendar or a search above the first one).
export const SIDE_SECTION = 'side-section grid grid-cols-[minmax(0,1fr)] gap-px [.side-section+&]:mt-4'
export const SIDE_TITLE = 'flex h-7 items-center gap-1 pr-1 pl-2 text-xs font-semibold text-muted'
export const SIDE_EMPTY = 'px-2 py-1 text-xs text-muted'

/** Standard sidebar nav item (use inside an AppPage sidebar). */
export function SideItem({
  icon,
  label,
  active,
  count,
  onClick,
  colour,
  to,
}: {
  icon?: IconName
  label: ReactNode
  active?: boolean
  count?: ReactNode
  onClick?: () => void
  colour?: string
  to?: string
}) {
  const inner = (
    <>
      {colour ? <Dot colour={colour} /> : icon ? <Icon name={icon} size={16} /> : null}
      <span className="min-w-0 flex-1 truncate">{label}</span>
      {count != null && count !== 0 && (
        <span className={cn('side-count text-xs tabular-nums', active ? 'text-accent' : 'text-muted')}>{count}</span>
      )}
    </>
  )
  if (to)
    return (
      <Link to={to} className={sideItemClass(active && 'active')} aria-current={active ? 'page' : undefined} onClick={onClick}>
        {inner}
      </Link>
    )
  return (
    <button type="button" className={sideItemClass(active && 'active')} aria-current={active ? 'page' : undefined} onClick={onClick}>
      {inner}
    </button>
  )
}

export function SideSection({ title, action, children }: { title?: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <div className={SIDE_SECTION}>
      {title && (
        <div className={SIDE_TITLE}>
          <span className="min-w-0 flex-1">{title}</span>
          {action}
        </div>
      )}
      {children}
    </div>
  )
}
