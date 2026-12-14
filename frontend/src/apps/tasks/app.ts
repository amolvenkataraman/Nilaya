// Tasks: what the app hands the shell (sdk/app.ts). Its menu entry comes from server/apps/tasks/app.toml.
import { defineApp, type ShortcutGroup } from '@nilaya/sdk'
import { HELP } from './commands'
import { DASH_TODAY_PARAMS, overviewQuery, taskListQuery } from './queries'

/** Settings › Keyboard shortcuts titles for the help's groups. */
const TITLES: Record<string, string> = {
  General: 'Tasks',
  Tasks: 'Tasks: in the list',
  'Go to': 'Tasks: go to',
  Layout: 'Tasks: layout',
}

export default defineApp({
  id: 'tasks',
  routes: [{ path: '/tasks', page: () => import('./TasksPage'), prefetch: (qc) => qc.prefetchQuery(overviewQuery(qc)) }],
  create: [
    {
      id: 'task',
      label: 'New task',
      short: 'Task',
      icon: 'plus',
      key: 'q',
      dialog: () => import('./QuickAdd').then((m) => ({ default: m.QuickAddDialog })),
    },
  ],
  palette: { search: () => import('./paletteSearch') },
  home: [
    {
      id: 'tasks',
      label: 'tasks',
      when: 'home.tasks',
      card: () => import('./TasksCard'),
      // The overview also seeds projects, labels and views.
      prefetch: (qc) => {
        qc.prefetchQuery(overviewQuery(qc))
        qc.prefetchQuery(taskListQuery(DASH_TODAY_PARAMS))
      },
    },
  ],
  links: [{ label: 'New task', sub: 'Quick add', create: 'task' }],
  shortcuts: HELP.map(([title, rows]): ShortcutGroup => [TITLES[title] ?? `Tasks: ${title}`, rows]),
  reminders: {
    section: 'auto',
    settings: 'tasks/settings',
    rows: [
      {
        kind: 'minutes',
        id: 'rm-todo',
        field: 'reminder_minutes',
        label: 'Tasks',
        hint: 'Before a task is due',
        presets: [0, 15, 30, 60, 180, 1440],
        when: 'tasks.reminders',
      },
    ],
  },
  feeds: [{ kind: 'tasks', label: 'Tasks with due dates', name: 'Tasks', icon: 'tasks' }],
  exports: () => import('./exports'),
})
