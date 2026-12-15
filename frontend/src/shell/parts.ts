// The platform's own parts that the registry treats like apps: Home (its route, quick links card) and Notifications
// (its route, Home's notifications card, its keys). Their menu entries come from their manifests too (server/nilaya/
// platform.toml). Settings, profiles, sign-in and the not-found page are routes of the shell itself (routes.tsx).
import { defineApp } from '../sdk/app'
import { prefetchHome } from './registry'

const home = defineApp({
  id: 'home',
  // Home's code and its cards' modules arrive together (shell/home/cards.ts).
  routes: [{ path: '/', page: () => import('./home/cards').then((m) => m.loadHome()), prefetch: (qc) => prefetchHome(qc) }],
  home: [{ id: 'links', label: 'links', card: () => import('./home/LinksCard'), size: 'wide' }],
})

const notifications = defineApp({
  id: 'notifications',
  routes: [{ path: '/notifications', page: () => import('./notifications/NotificationsPage') }],
  home: [
    {
      id: 'inbox',
      label: 'notifications',
      when: 'home.notifications',
      card: () => import('./home/InboxCard'),
      lazy: { title: 'Notifications', rows: 3 },
    },
  ],
  shortcuts: [
    [
      'Notifications',
      [
        ['j / k', 'Next / previous'],
        ['Enter', 'Open'],
        ['e', 'Read / unread'],
        ['#', 'Delete'],
      ],
    ],
  ],
})

export const PARTS = [home, notifications]
