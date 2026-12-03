// The route error screen. It reloads once when a deploy replaced the lazily loaded code, since only a reload can
// fix that. Part of the entry chunk (every route uses it), so it imports only plain primitives, never the overlays.
import { useRouteError } from 'react-router'
import { Button, buttonClass } from '../components/ui/button'
import { cardClass } from '../components/ui/card'
import { pageClass } from '../components/ui/page'
import { cn } from '../lib/cn'
import { isStaleChunkError, reloadForNewBuild } from '../lib/newBuild'

export const errorBox = cn(cardClass, 'mx-auto my-[10vh] grid gap-2 px-4 py-3')
export const errorPage = cn(pageClass(true), 'max-w-[96rem]')

export function RouteError() {
  const err = useRouteError() as Error | undefined
  // A new deploy replaced the lazily loaded chunks: reload once to pick up the new build.
  if (isStaleChunkError(err) && reloadForNewBuild()) return null
  return (
    <div className={errorPage}>
      <div className={cn(errorBox, 'max-w-[30rem]')}>
        <h1 className="text-lg font-semibold">Something went wrong</h1>
        <p className="text-sm text-muted">{err?.message || 'An unexpected error happened.'}</p>
        <p className="flex items-center gap-2">
          <Button onClick={() => window.location.reload()}>Reload</Button>
          <a className={buttonClass({ variant: 'ghost', className: 'hover:no-underline' })} href="/">
            Go home
          </a>
        </p>
      </div>
    </div>
  )
}
