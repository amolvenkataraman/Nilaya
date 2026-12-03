// The 404 page inside the app (with its chrome, so it loads lazily like any page).
import { Link } from 'react-router'
import { AppShell } from '../components/AppShell'
import { cn } from '../lib/cn'
import { errorBox, errorPage } from './RouteError'

export default function NotFound() {
  return (
    <AppShell app="home" title="Nilaya" pageTitle="Not found">
      <div className={errorPage}>
        <div className={cn(errorBox, 'max-w-[28rem] text-center')}>
          <h1 className="text-lg font-semibold">Page not found</h1>
          <p className="text-sm text-muted">That page doesn't exist. It may have moved, or the link may be wrong.</p>
          <p>
            <Link to="/">Go home</Link>
          </p>
        </div>
      </div>
    </AppShell>
  )
}
