// A card on Home: a titled head with actions (counts, links, buttons), then the body. Apps' Home cards use it; Home
// (shell/home/grid.tsx) places them in its grid.
import type { ReactNode } from 'react'
import type { IconName } from './Icon'
import { cardClass, CardHead } from './ui/card'
import { cn } from '../lib/cn'

export function DashCard({
  title,
  icon,
  titleId,
  actions,
  busy,
  children,
}: {
  title: ReactNode
  icon?: IconName
  titleId?: string
  /** Right of the title: counts, links, buttons. */
  actions?: ReactNode
  busy?: boolean
  children: ReactNode
}) {
  return (
    <section
      className={cn(cardClass, 'flex flex-1 flex-col')}
      aria-labelledby={busy ? undefined : titleId}
      aria-busy={busy || undefined}
      aria-label={busy && typeof title === 'string' ? title : undefined}
    >
      <CardHead title={title} icon={icon} titleId={titleId}>
        {actions}
      </CardHead>
      {children}
    </section>
  )
}
