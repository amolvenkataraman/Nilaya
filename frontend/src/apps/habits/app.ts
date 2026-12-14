// Habits: what the app hands the shell (sdk/app.ts). Its menu entry comes from server/apps/habits/app.toml.
import { defineApp } from '@nilaya/sdk'

export default defineApp({
  id: 'habits',
  routes: [{ path: '/habits/*', page: () => import('./HabitsPage') }],
  home: [{ id: 'habits', label: 'habits', when: 'home.habits', card: () => import('./HabitsCard'), lazy: { title: 'Habits', rows: 4 } }],
  links: [{ label: 'Progress', sub: 'Habits', to: '/habits/progress' }],
  shortcuts: [
    [
      'Habits',
      [
        ['n', 'New habit'],
        ['t', 'Today'],
        ['w', 'Progress grid'],
        ['j / k', 'Move between habits (or ↓ ↑)'],
        ['Space', 'Check off, or add to a measurable habit'],
        ['+ / −', 'Add / subtract (measurable)'],
        ['s', 'Skip or unskip today'],
        ['Enter', 'Open stats and history'],
        ['e', 'Edit the habit'],
        ['Alt ↑ ↓', 'Move the habit up / down'],
        ['Esc', 'Back from a habit / close'],
        ['?', 'Habits shortcuts'],
      ],
    ],
  ],
  reminders: {
    section: 'app',
    settings: 'habits/settings',
    rows: [
      {
        kind: 'time',
        field: 'nudge_time',
        toggle: 'evening_nudge',
        label: 'Habits evening nudge',
        hint: 'A reminder about habits not done yet today',
        timeLabel: 'Nudge time',
        toggleLabel: 'Evening nudge',
        when: 'habits.reminders',
      },
    ],
  },
})
