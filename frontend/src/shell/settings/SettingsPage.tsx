// Settings: one scrolling page of sections (profile, preferences, password, two-step sign-in, appearance, devices, shortcuts,
// the apps' own sections, developer tools, staff links) with a sidebar that follows the scroll, plus the staff Usage page
// at /settings/usage.
import { lazy, type ReactNode, Suspense, useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { AppPage } from '../AppPage'
import { SideItem, SideSection, sideItemClass } from '../../components/ui'
import { Icon, type IconName } from '../../components/Icon'
import { cardClass, ErrorBox, pageClass, SkeletonRows } from '../../components/ui'
import { cn } from '../../lib/cn'
import { useMe } from '../../lib/account'
import { ApiKeysSection } from './ApiKeys'
import { AppearanceSection } from './Appearance'
import { DevicesSection } from './Devices'
import { FeedsSection } from './Feeds'
import { FEEDS as FEED_KINDS, SETTINGS as APP_SECTIONS } from '../registry'
import { enabled } from '../../lib/apps'
import { GuidesSection } from './Guides'
import { MaintenancePage } from './Maintenance'
import { AdminSection, MoreSection } from './MoreLinks'
import { PasswordSection } from './Password'
import { PlaceSourcesPage } from './PlaceSources'
import { PreferencesSection } from './Preferences'
import { ProfileSection } from './Profile'
import { ShortcutsSection } from './Shortcuts'
import { TwoStepSection } from './TwoStep'
import { UsagePage } from './Usage'

interface SectionDef {
  id: string
  label: string
  icon: IconName
}
const ACCOUNT: SectionDef[] = [
  { id: 'set-profile', label: 'Profile', icon: 'user' },
  { id: 'set-preferences', label: 'Preferences', icon: 'settings' },
  { id: 'set-password', label: 'Password', icon: 'shield' },
  { id: 'set-2fa', label: 'Two-step sign-in', icon: 'lock' },
  { id: 'set-appearance', label: 'Appearance', icon: 'sun' },
  { id: 'set-devices', label: 'Devices', icon: 'smartphone' },
  { id: 'set-keys', label: 'Keyboard shortcuts', icon: 'command' },
]
/** Sections of the apps that are on (their definitions' `settings`), in the sidebar's Apps group. */
const APPS: (SectionDef & { Section: ReturnType<typeof lazy> })[] = APP_SECTIONS.map((a) => ({
  id: a.id,
  label: a.title,
  icon: a.icon,
  Section: lazy(a.section),
}))
const FEEDS = FEED_KINDS.length > 0
const DEVELOPER: SectionDef[] = [
  { id: 'set-api', label: 'API keys', icon: 'code' },
  ...(FEEDS ? [{ id: 'set-feeds', label: 'Calendar feeds', icon: 'calendar' } as const] : []),
  { id: 'set-guides', label: 'Guides', icon: 'book' },
]
const ADMIN: SectionDef = { id: 'set-admin', label: 'Admin', icon: 'wrench' }
const SUBPAGES: Record<string, { title: string; staff: boolean; render: () => ReactNode }> = {
  usage: { title: 'Usage', staff: true, render: () => <UsagePage /> },
  maintenance: { title: 'Maintenance', staff: true, render: () => <MaintenancePage /> },
  ...(enabled('placewise') && { 'place-sources': { title: 'Place data sources', staff: false, render: () => <PlaceSourcesPage /> } }),
}
const MORE: SectionDef = { id: 'set-links', label: 'More', icon: 'external' }

/** Highlight the section nearest the top of the viewport; `#set-…` in the URL scrolls to that section. */
function useActiveSection(ids: string[], enabled: boolean): [string, (id: string) => void] {
  const [active, setActive] = useState(ids[0])
  const lockUntil = useRef(0) // after a click, keep the clicked item even if the page can't scroll that far
  const key = ids.join(',')
  const { hash } = useLocation()
  useEffect(() => {
    if (!enabled) return
    // Active = the last section whose heading has passed 30% of the viewport (the first one at the top).
    const list = key.split(',')
    const onScroll = () => {
      if (Date.now() < lockUntil.current) return
      const line = window.innerHeight * 0.3
      let id = list[0]
      for (const s of list) {
        const el = document.getElementById(s)
        if (el && el.getBoundingClientRect().top <= line) id = s
      }
      setActive(id)
    }
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [key, enabled])
  const go = (id: string) => {
    lockUntil.current = Date.now() + 1000
    setActive(id)
    document.getElementById(id)?.closest('section')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
  useEffect(() => {
    if (!enabled || !hash) return
    const id = decodeURIComponent(hash.slice(1))
    // Sections below the profile render after /me loads: wait a frame for layout.
    const t = setTimeout(() => {
      lockUntil.current = Date.now() + 1000
      setActive(id)
      document.getElementById(id)?.closest('section')?.scrollIntoView({ block: 'start' })
    }, 50)
    return () => clearTimeout(t)
  }, [hash, enabled])
  return [active, go]
}

export default function SettingsPage() {
  const me = useMe()
  const sub = useParams()['*'] ?? ''
  const navigate = useNavigate()
  const staff = !!me.data?.is_staff
  // Pages of their own under /settings/: staff Usage and Maintenance, and where place data comes from.
  const page = SUBPAGES[sub] ? sub : null
  const usage = page !== null
  const ids = [...ACCOUNT, ...APPS, ...DEVELOPER, ...(staff ? [ADMIN] : []), MORE].map((s) => s.id)
  const [active, go] = useActiveSection(ids, !usage)
  const open = (id: string) => (usage ? navigate(`/settings#${id}`) : go(id))
  const item = (s: SectionDef) => (
    <SideItem key={s.id} icon={s.icon} label={s.label} active={!usage && active === s.id} onClick={() => open(s.id)} />
  )
  const sidebar = (
    <>
      <SideSection>{ACCOUNT.map(item)}</SideSection>
      {APPS.length > 0 && <SideSection title="Apps">{APPS.map(item)}</SideSection>}
      <SideSection title="Developer">{DEVELOPER.map(item)}</SideSection>
      {staff && (
        <SideSection title="Admin">
          <SideItem icon="chart" label="Usage" active={page === 'usage'} to="/settings/usage" />
          <SideItem icon="wrench" label="Maintenance" active={page === 'maintenance'} to="/settings/maintenance" />
          <a className={sideItemClass()} href="/admin/">
            <Icon name="wrench" size={16} />
            <span className="min-w-0 flex-1 truncate">Admin site</span>
            <Icon name="external" size={12} />
          </a>
        </SideSection>
      )}
      <SideSection>{item(MORE)}</SideSection>
    </>
  )
  const loading = (
    <div className={cardClass}>
      <SkeletonRows rows={5} />
    </div>
  )
  return (
    <AppPage sidebar={sidebar} pageTitle={page ? SUBPAGES[page].title : 'Settings'}>
      <div className={cn(pageClass(true), page === 'usage' ? 'max-w-[72rem]' : 'max-w-[52rem]')}>
        {page ? (
          !SUBPAGES[page].staff ? (
            SUBPAGES[page].render()
          ) : me.isPending ? (
            loading
          ) : staff ? (
            SUBPAGES[page].render()
          ) : (
            <ErrorBox error={me.error ?? new Error(`${SUBPAGES[page].title} is visible to staff only.`)} />
          )
        ) : (
          <>
            {me.data ? (
              <ProfileSection me={me.data} />
            ) : me.isPending ? (
              loading
            ) : (
              <div className={cardClass}>
                <ErrorBox error={me.error} retry={() => me.refetch()} />
              </div>
            )}
            <PreferencesSection />
            <PasswordSection />
            <TwoStepSection />
            <AppearanceSection />
            <DevicesSection />
            <ShortcutsSection />
            {APPS.map(({ id, Section }) => (
              <Suspense key={id} fallback={loading}>
                <Section />
              </Suspense>
            ))}
            <ApiKeysSection />
            {FEEDS && <FeedsSection />}
            <GuidesSection />
            {staff && <AdminSection />}
            <MoreSection username={me.data?.username} />
          </>
        )}
      </div>
    </AppPage>
  )
}
