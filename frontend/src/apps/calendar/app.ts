// Calendar: what the app hands the shell (sdk/app.ts). Its menu entry comes from server/apps/calendar/app.toml.
import { dayKey, defineApp, enabled, type ShortcutRow } from '@nilaya/sdk'
import { agendaQuery, calendarsQuery, DASH_AGENDA_DAYS, insightsQuery } from './queries'

export default defineApp({
  id: 'calendar',
  routes: [
    { path: '/calendar/*', page: () => import('./CalendarPage'), prefetch: (qc) => qc.prefetchQuery(calendarsQuery()) },
    { path: '/calendar/public/:id', page: () => import('./PublicCalendar'), access: 'public' },
    { path: '/calendar/countdown/:id/:which?', page: () => import('./Countdown'), access: 'public' },
    // Someone's busy times: public, shown without the app's chrome when signed out (signed in, /calendar/* has it).
    { path: '/calendar/availability/:username', page: () => import('./PublicAvailability'), access: 'signed-out' },
  ],
  create: [{ id: 'event', label: 'New event', short: 'Event', icon: 'calendar', to: '/calendar?new=1' }],
  palette: { actions: [{ id: 'a-insights', label: 'Calendar insights', icon: 'chart', to: '/calendar?insights=week' }] },
  home: [
    {
      id: 'agenda',
      label: 'the agenda',
      when: 'home.calendar',
      card: () => import('./AgendaCard'),
      prefetch: (qc) => qc.prefetchQuery(agendaQuery(DASH_AGENDA_DAYS)),
    },
    {
      id: 'week',
      label: 'this week',
      when: 'home.calendar',
      card: () => import('./WeekCard'),
      prefetch: (qc) => qc.prefetchQuery(insightsQuery('week', dayKey(new Date()))),
    },
  ],
  links: [{ label: 'New event', sub: 'Calendar', create: 'event' }],
  shortcuts: [
    [
      'Calendar',
      [
        ['t', 'Today'],
        ['j / k', 'Next / previous (also → ←, . ,)'],
        ['Ctrl ← / →', 'Previous / next'],
        ['Ctrl Shift ← / →', 'A year back / forward'],
        ['m', 'Month'],
        ['w', 'Week'],
        ['d', 'Day'],
        ['a', 'Agenda'],
        ['n', 'New event'],
        ['c', 'New event at the next quarter hour'],
        ...(enabled('calendar.tasks') ? [['q', 'Add a task'] as ShortcutRow] : []),
        ['s', 'Subscribe to a calendar'],
        ['i', 'Insights'],
        ['/', 'Search events'],
        ['e', 'Edit the open event'],
        ['Del', 'Delete the open event'],
      ],
    ],
  ],
  reminders: {
    section: 'auto',
    settings: 'calendar/settings',
    rows: [
      {
        kind: 'minutes',
        id: 'rm-event',
        field: 'event_minutes',
        label: 'Events',
        hint: 'Before a timed event starts',
        presets: [0, 5, 10, 15, 30, 60, 120, 1440],
        when: 'calendar.reminders',
      },
      {
        kind: 'minutes',
        id: 'rm-deadline',
        field: 'deadline_minutes',
        label: 'Deadlines',
        hint: 'Before a calendar deadline',
        presets: [0, 60, 180, 720, 1440, 2880, 10080],
        when: 'calendar.reminders',
      },
      {
        kind: 'time',
        field: 'agenda_time',
        toggle: 'daily_agenda',
        label: 'Morning agenda',
        hint: "A summary of the day's events and tasks",
        timeLabel: 'Agenda time',
        toggleLabel: 'Send a morning agenda',
        when: 'calendar.reminders',
      },
      {
        kind: 'switch',
        field: 'deadlines_to_tasks',
        label: 'Deadlines become tasks',
        hint: 'Each new calendar deadline also gets a task in your Inbox',
        toggleLabel: 'Turn deadlines into tasks',
        when: 'calendar.tasks',
      },
    ],
  },
  feeds: [{ kind: 'calendar', label: 'Calendar events', name: 'Calendar', icon: 'calendar' }],
})
