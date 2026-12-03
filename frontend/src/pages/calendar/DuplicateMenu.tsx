// "Duplicate" in the event peek: a copy at the same time to edit, the next day, the next week, or any number of
// days later or earlier.
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { Button, buttonClass, MenuItem, MenuSeparator, Popover } from '../../components/ui'
import type { CalEvent } from '../../lib/types'
import { useDuplicateEvent } from './api'

/** Duplicate "N days later": up to ten years either way. */
const MAX_DUP_DAYS = 3650

/** Duplicate: same time (then edit), next day, next week, or any number of days later or earlier. */
export function DuplicateMenu({ id, onEdit }: { id: string; onEdit: (copy: CalEvent) => void }) {
  const duplicate = useDuplicateEvent()
  const [days, setDays] = useState('1')
  const n = Number(days)
  const ok = Number.isInteger(n) && Math.abs(n) <= MAX_DUP_DAYS
  return (
    <Popover
      label="Duplicate"
      width="15rem"
      trigger={(p) => (
        <button
          {...p}
          type="button"
          className={buttonClass({ variant: 'ghost', size: 'sm', icon: true })}
          aria-label="Duplicate event"
          title="Duplicate"
        >
          <Icon name="copy" />
        </button>
      )}
    >
      {(close) => {
        const dup = (d: number, edit = false) => {
          close()
          duplicate.mutate({ id, days: d }, { onSuccess: (c) => edit && onEdit(c) })
        }
        return (
          <>
            <MenuItem icon="copy" onClick={() => dup(0, true)}>
              Same time, then edit
            </MenuItem>
            <MenuItem icon="copy" onClick={() => dup(1)}>
              Next day
            </MenuItem>
            <MenuItem icon="copy" onClick={() => dup(7)}>
              Next week
            </MenuItem>
            <MenuSeparator />
            <form
              className="flex items-center gap-1.5 px-2 py-1"
              onSubmit={(ev) => {
                ev.preventDefault()
                if (ok) dup(n)
              }}
            >
              <input
                className="h-7 w-18 rounded-sm border border-border bg-surface px-2.5 text-sm text-fg focus:border-accent focus:shadow-[0_0_0_3px_color-mix(in_srgb,var(--app-accent)_18%,transparent)] focus:outline-none"
                type="number"
                min={-MAX_DUP_DAYS}
                max={MAX_DUP_DAYS}
                step={1}
                value={days}
                onChange={(ev) => setDays(ev.target.value)}
                aria-label="Days later (negative for earlier)"
              />
              <span className="text-xs text-muted">days later</span>
              <Button type="submit" size="sm" disabled={!ok}>
                Copy
              </Button>
            </form>
          </>
        )
      }}
    </Popover>
  )
}
