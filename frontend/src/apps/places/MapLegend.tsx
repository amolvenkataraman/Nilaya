// The places map's legend: pin colours by status, and the suggestion, group, "you" and photo heat marks
// when the map shows them. Hidden on phones.
import { cn, useExport } from '@nilaya/sdk'
import { Icon } from '@nilaya/sdk/ui'
import { STATUSES } from './api'
import { PIN_PATH } from './placeMarkers'

const pinFill = { saved: 'fill-accent', want_to_go: 'fill-warning', visited: 'fill-success' } as const
const dot = 'size-2.5 flex-none rounded-full border-[1.5px]'

export function MapLegend({ suggested, you, heat }: { suggested: boolean; you: boolean; heat: boolean }) {
  // Photos' heat gradient swatch (its exports): the heat layer is only on while Photos is.
  const HeatRamp = useExport('photos', 'HeatRamp')
  return (
    <ul
      className="absolute bottom-3 left-3 z-500 m-0 flex max-w-[calc(100%-6rem)] flex-wrap gap-x-3 gap-y-1 rounded-md bg-[color-mix(in_srgb,var(--app-surface)_92%,transparent)] px-2.5 py-1.5 text-xs text-fg shadow-pop max-md:hidden"
      aria-label="Map legend"
    >
      {STATUSES.map((s) => (
        <li key={s.key} className="inline-flex items-center gap-1.5">
          <span className={cn('relative inline-block h-3.5 w-2.75 flex-none', s.key === 'visited' && 'mr-0.75')} aria-hidden="true">
            <svg
              viewBox="0 0 28 36"
              className={cn(
                'block size-full overflow-visible stroke-white stroke-2 drop-shadow-[0_0_0.5px_rgba(0,0,0,0.5)]',
                pinFill[s.key],
              )}
            >
              <path d={PIN_PATH} />
            </svg>
            {s.key === 'visited' && (
              <span className="absolute -top-0.5 -right-1 box-border flex size-[7px] rounded-full bg-white p-[0.5px] text-success shadow-[0_0_0_1px_var(--app-success)] [&>svg]:size-full">
                <Icon name="check" size={7} />
              </span>
            )}
          </span>
          {s.label}
        </li>
      ))}
      {suggested && (
        <li className="inline-flex items-center gap-1.5">
          <span className={cn(dot, 'border-dashed border-accent bg-transparent')} />
          Suggested
        </li>
      )}
      <li className="inline-flex items-center gap-1.5">
        <span className="inline-grid h-4 min-w-4 place-items-center rounded-full bg-fg px-1 text-3xs text-bg">3</span>Group
      </li>
      {you && (
        <li className="inline-flex items-center gap-1.5">
          <span className={cn(dot, 'border-white bg-[#2563eb] shadow-[0_0_0_1px_var(--app-border)]')} />
          You
        </li>
      )}
      {heat && HeatRamp && (
        <li className="inline-flex items-center gap-1.5">
          Photos <HeatRamp /> more
        </li>
      )}
    </ul>
  )
}
