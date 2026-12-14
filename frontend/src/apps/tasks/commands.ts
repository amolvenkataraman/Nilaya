// Tasks keyboard shortcuts (the classic Tasks page's keys) as one command table: each command names the
// keys it answers and the line it shows in the "?" help, so the help can't drift from what the keys do. Data only:
// app.ts lists HELP in Settings › Keyboard shortcuts without loading the page (Shortcuts.tsx has the keys' handler).
import type { SmartView } from './qs'
import type { LayoutName } from './useTasksUrl'

type Group = 'General' | 'Tasks' | 'Go to' | 'Layout'
export type CommandId =
  | 'quickAdd'
  | 'search'
  | 'help'
  | 'focus'
  | 'sidebar'
  | 'escape'
  | 'move'
  | 'open'
  | 'select'
  | 'edit'
  | 'complete'
  | 'favourite'
  | 'dueToday'
  | 'priority'
  | 'delete'
  | 'selectAll'
  | 'go'
  | 'layout'

interface Command {
  id: CommandId
  group: Group
  /** Keys as typed ("g i" is g, then i). */
  shown: string
  label: string
  /** Event keys it answers; a "g"/"v" prefix arrives as "g:i", Ctrl/Cmd+A as "ctrl+a". */
  keys: string[]
  /** For go/layout: the view or layout. */
  arg?: string
}

const go = (key: string, view: SmartView, label: string): Command => ({
  id: 'go',
  group: 'Go to',
  shown: `g ${key}`,
  label,
  keys: [`g:${key}`],
  arg: view,
})
const layout = (key: string, name: LayoutName, label: string): Command => ({
  id: 'layout',
  group: 'Layout',
  shown: `v ${key}`,
  label,
  keys: [`v:${key}`],
  arg: name,
})

export const COMMANDS: readonly Command[] = [
  { id: 'quickAdd', group: 'General', shown: 'q', label: 'Quick add', keys: ['q', 'n'] },
  { id: 'search', group: 'General', shown: '/', label: 'Search', keys: ['/'] },
  { id: 'help', group: 'General', shown: '?', label: 'Show shortcuts', keys: ['?'] },
  { id: 'focus', group: 'General', shown: 'f', label: 'Focus mode', keys: ['f'] },
  { id: 'sidebar', group: 'General', shown: '[', label: 'Toggle sidebar', keys: ['['] },
  { id: 'escape', group: 'General', shown: 'Esc', label: 'Close / clear selection', keys: ['Escape'] },
  { id: 'move', group: 'Tasks', shown: 'j / k', label: 'Next / previous', keys: ['j', 'k', 'ArrowDown', 'ArrowUp'] },
  { id: 'open', group: 'Tasks', shown: 'Enter', label: 'Open details', keys: ['Enter', 'o'] },
  { id: 'select', group: 'Tasks', shown: 'x', label: 'Select', keys: ['x'] },
  { id: 'edit', group: 'Tasks', shown: 'e', label: 'Edit title', keys: ['e'] },
  { id: 'complete', group: 'Tasks', shown: 'd', label: 'Complete', keys: ['d'] },
  { id: 'favourite', group: 'Tasks', shown: 's', label: 'Favourite', keys: ['s'] },
  { id: 'dueToday', group: 'Tasks', shown: 't', label: 'Due today', keys: ['t'] },
  { id: 'priority', group: 'Tasks', shown: '1 – 4', label: 'Priority low → urgent', keys: ['1', '2', '3', '4'] },
  { id: 'delete', group: 'Tasks', shown: 'Del', label: 'Delete', keys: ['Delete', 'Backspace'] },
  { id: 'selectAll', group: 'Tasks', shown: 'Ctrl A', label: 'Select all', keys: ['ctrl+a'] },
  go('i', 'inbox', 'Inbox'),
  go('t', 'today', 'Today'),
  go('u', 'upcoming', 'Upcoming'),
  go('o', 'overdue', 'Overdue'),
  go('n', 'nodate', 'No date'),
  go('f', 'favorites', 'Favourites'),
  go('a', 'assigned', 'Assigned to me'),
  go('d', 'done', 'Completed'),
  layout('l', 'list', 'List'),
  layout('b', 'board', 'Board'),
  layout('t', 'table', 'Table'),
  layout('c', 'calendar', 'Calendar'),
  layout('g', 'timeline', 'Timeline'),
]

export const GROUPS: readonly Group[] = ['General', 'Tasks', 'Go to', 'Layout']

/** The same table as text, by group, for Settings › Keyboard shortcuts. */
export const HELP: [group: string, rows: [keys: string, label: string][]][] = GROUPS.map((g) => [
  g,
  COMMANDS.filter((c) => c.group === g).map((c): [string, string] => [c.shown, c.label]),
])
