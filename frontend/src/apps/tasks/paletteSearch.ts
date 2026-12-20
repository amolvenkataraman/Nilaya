// Tasks in the command palette: its views and projects (ranked by name with the pages), the tasks a search finds
// (GET /tasks/?q=, after typing stops), and "Add task "…"" for what's typed.
import { useQuery } from '@tanstack/react-query'
import { dueLabel, get, type PaletteEntry, type PaletteResults, type TaskPage, toast } from '@nilaya/sdk'
import { useCreateTask, useProjects } from './queries'

const VIEWS: [view: string, label: string][] = [
  ['today', 'Today'],
  ['upcoming', 'Upcoming'],
  ['overdue', 'Overdue'],
  ['inbox', 'Inbox'],
  ['done', 'Completed tasks'],
]

export default function usePaletteSearch(q: string, settled: string): PaletteResults {
  const projects = useProjects().data
  const create = useCreateTask()
  const found = useQuery({
    queryKey: ['tasks', 'search', settled],
    queryFn: ({ signal }) => get<TaskPage>('tasks/', { q: settled, limit: 8, sort: 'updated' }, signal),
    enabled: settled.length >= 2,
    staleTime: 10_000,
  })
  const views: PaletteEntry[] = VIEWS.map(([v, label]) => ({
    id: 'v' + v,
    group: 'Task views',
    label,
    icon: 'tasks',
    to: `/tasks?view=${v}`,
  }))
  const projs: PaletteEntry[] = (projects ?? [])
    .filter((p) => !p.is_inbox)
    .map((p) => ({
      id: 'pr' + p.id,
      group: 'Projects',
      label: p.name,
      icon: 'folder',
      colour: p.colour,
      hint: p.open_count ? String(p.open_count) : undefined,
      to: `/tasks?project=${p.id}`,
    }))
  const tasks: PaletteEntry[] = (found.data?.items ?? []).map((t) => ({
    id: 't' + t.id,
    group: 'Tasks',
    label: t.title,
    icon: t.done ? 'check' : 'tasks',
    hint: t.due ? dueLabel(t.due) : undefined,
    to: `/tasks?view=all&task=${t.id}`,
  }))
  const add: PaletteEntry[] = q
    ? [
        {
          id: 'create',
          group: 'Create',
          label: `Add task "${q}"`,
          icon: 'plus',
          run: () =>
            create.mutate({ quick: q }, { onSuccess: (t) => toast.show(`Added "${t.title}" to ${t.project_id ? 'your tasks' : 'Inbox'}`) }),
        },
      ]
    : []
  return { entries: [...views, ...projs], found: [...tasks, ...add], busy: found.isFetching }
}
