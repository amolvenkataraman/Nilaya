// Home › Quick links: one tap to the things people start most (a new event or task, habits progress, …), each app's
// own (its definition's `links`), for the apps that are on.
import { Link } from 'react-router'
import { AppLogo } from '../AppPage'
import { DashCard } from '../../components/DashCard'
import { useGlobals } from '../globals'
import { menu } from '../nav'
import { LINKS } from '../registry'

export default function LinksCard() {
  const { openCreate } = useGlobals()
  const tile =
    'flex min-w-0 items-center gap-2.5 rounded-sm border-0 bg-transparent p-2 text-left text-sm text-fg hover:bg-hover hover:no-underline'
  return (
    <DashCard title="Quick links" icon="zap" titleId="links-h">
      <div className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-0.5 p-1.5 max-md:grid-cols-2">
        {LINKS.map((l) => {
          const app = menu().apps.find((a) => a.id === l.app)
          const inner = (
            <>
              {app && <AppLogo app={app} size={2} />}
              <span className="grid min-w-0 leading-[1.25]">
                <span className="truncate">{l.label}</span>
                <span className="truncate text-xs text-muted">{l.sub}</span>
              </span>
            </>
          )
          return l.create ? (
            <button key={l.label} type="button" className={tile} onClick={() => openCreate(l.create!)}>
              {inner}
            </button>
          ) : (
            <Link key={l.label} to={l.to ?? '/'} className={tile}>
              {inner}
            </Link>
          )
        })}
      </div>
    </DashCard>
  )
}
