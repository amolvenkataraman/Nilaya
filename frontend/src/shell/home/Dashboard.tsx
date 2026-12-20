// Home: a calm, dense personal command centre. Today's agenda (now/next), tasks due, the week in
// hours, habits, unread notifications and quick links, in a grid that folds to two columns and then one.
import { Link } from 'react-router'
import { AppPage } from '../AppPage'
import { Icon } from '../../components/Icon'
import { useGlobals } from '../globals'
import { Button, buttonClass, Kbd, SearchBox, useNow } from '../../components/ui'
import { dayKey, fmtLongDate, fmtTime, greeting } from '../../lib/dates'
import { useMe } from '../../lib/account'
import { CREATE, HOME_CARDS } from '../registry'
import { CARDS, SUMMARIES } from './cards'
import { DashSlot, dashLayout, namedAreas } from './grid'

const GRID = namedAreas(HOME_CARDS.map((c) => c.id))

/** Live clock, its own tiny component so the page doesn't re-render every second. */
function Clock() {
  const t = useNow(1000)
  return (
    <time className="ml-2 text-md font-medium tracking-normal text-muted tabular-nums" dateTime={t.toISOString()}>
      {fmtTime(t)}
    </time>
  )
}

export default function Dashboard() {
  const me = useMe().data
  const now = useNow(30_000)
  const { openCreate } = useGlobals()
  // Each card's phrases for the line under the greeting ("Standup in 5 min", "2 tasks due").
  const summary = SUMMARIES.flatMap((use) => use(now))

  return (
    <AppPage title="Home">
      <div className="mx-auto max-w-[100rem] px-6 pt-5 pb-8 max-md:px-3 max-md:pt-3.5 max-md:pb-6 min-[1800px]:max-w-[160rem]">
        <header className="mb-4 flex flex-wrap items-end gap-4">
          <div className="min-w-0 flex-1">
            <h1 className="text-xl font-semibold tracking-[-0.02em] max-md:text-lg">
              {greeting(now)}
              {me?.first_name ? `, ${me.first_name}` : ''} <Clock />
            </h1>
            <p className="mt-0.5 text-sm text-muted">
              <time dateTime={dayKey(now)}>{fmtLongDate(now)}</time>
              {summary.map((s) => (
                <span key={s}>
                  <span aria-hidden="true"> · </span>
                  {s}
                </span>
              ))}
            </p>
          </div>
          <search className="w-[min(18rem,100%)] max-md:order-3 max-md:w-full">
            <form
              onSubmit={(e) => {
                // Navigate (not a form post) so the page's CSP form-action 'self' stays strict.
                e.preventDefault()
                const q = (new FormData(e.currentTarget).get('q') ?? '').toString().trim()
                if (q) window.open(`https://duckduckgo.com/?q=${encodeURIComponent(q)}`, '_blank', 'noopener,noreferrer')
              }}
            >
              <SearchBox name="q" placeholder="Search DuckDuckGo" aria-label="Search DuckDuckGo" maxLength={300} />
            </form>
          </search>
          <div className="flex gap-2 max-md:hidden">
            {CREATE.map((c) =>
              c.dialog ? (
                <Button key={c.id} onClick={() => openCreate(c.id)}>
                  <Icon name={c.icon} />
                  {c.short}
                  {c.key && <Kbd className="ml-1">{c.key.toUpperCase()}</Kbd>}
                </Button>
              ) : (
                <Link key={c.id} className={buttonClass({ className: 'hover:no-underline' })} to={c.to ?? '/'}>
                  <Icon name={c.icon} />
                  {c.short}
                </Link>
              ),
            )}
          </div>
        </header>

        <div className={dashLayout(GRID)}>
          {HOME_CARDS.map((c) => {
            const Card = CARDS.get(c.id)?.Card
            return (
              Card && (
                <DashSlot key={c.id} id={c.id} grid={GRID} wide={c.size === 'wide'} label={c.label} lazy={c.lazy}>
                  <Card />
                </DashSlot>
              )
            )
          })}
        </div>
      </div>
    </AppPage>
  )
}
