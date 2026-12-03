// The Tasks layouts other than the list: board, calendar, timeline and table. All but the table load on demand.
import { lazy, type RefObject } from 'react'
import { QueryView, SkeletonRows } from '../../components/ui'
import type { Sort } from '../../lib/qs'
import type { Label, Task } from '../../lib/types'
import type { Selection } from './selection'
import { TaskTable } from './TaskTable'
import type { ListData } from './useListData'
import type { LayoutName } from './useTasksUrl'

const Board = lazy(() => import('./Board').then((m) => ({ default: m.Board })))
const Timeline = lazy(() => import('./Timeline').then((m) => ({ default: m.Timeline })))
const Calendar = lazy(() => import('./Calendar').then((m) => ({ default: m.Calendar })))

const loading = <SkeletonRows rows={8} />

export function TaskLayouts({
  layout,
  data,
  projectId,
  listProject,
  q,
  task,
  selected,
  labels,
  hidden,
  sel,
  writable,
  boardOrder,
  table,
  onOpen,
  onToggle,
}: {
  layout: Exclude<LayoutName, 'list'>
  data: ListData
  /** The project the page shows (the board needs one). */
  projectId: string | null
  /** The project new calendar tasks go to: the page's, or the inbox on Inbox. */
  listProject: string | null
  q: string
  /** The task open in the drawer. */
  task: string | null
  /** The drawer's task, else the keyboard cursor. */
  selected: string | null
  labels?: Label[]
  hidden: Set<string>
  sel: Selection
  writable: boolean
  boardOrder: RefObject<() => Task[]>
  table: {
    tasks: Task[]
    total: number
    pathOf: Map<string, string>
    /** The list's server sort and its setter; none on Done, which has one order. */
    sort?: Sort
    onSort?: (s: Sort | null) => void
    /** Sentinels that load the next page of the open and done lists as they scroll into view. */
    moreRef: RefObject<HTMLDivElement | null>
    doneMoreRef: RefObject<HTMLDivElement | null>
  }
  onOpen: (t: Task) => void
  onToggle: (t: Task) => void
}) {
  const { params, tasks, done } = data
  if (layout === 'board')
    return projectId ? (
      <Board
        projectId={projectId}
        labels={labels}
        q={q}
        onOpen={onOpen}
        writable={writable}
        hidden={hidden}
        sel={sel}
        selected={selected}
        orderRef={boardOrder}
      />
    ) : null
  if (!params) return loading
  if (layout === 'calendar')
    return <Calendar base={params} labels={labels} projectId={listProject} hidden={hidden} onOpen={onOpen} selected={task} />
  if (layout === 'timeline')
    return (
      <QueryView query={data.timeline} skeleton={loading}>
        {() => <Timeline tasks={data.tlItems} onOpen={onOpen} selected={selected} />}
      </QueryView>
    )
  if (tasks.isPending) return loading
  return (
    <QueryView query={tasks} skeleton={loading}>
      {() => (
        <>
          <TaskTable
            tasks={table.tasks}
            total={table.total}
            more={!!tasks.hasNextPage || !!done.hasNextPage}
            labels={labels}
            pathOf={table.pathOf}
            onOpen={onOpen}
            onToggle={onToggle}
            selected={selected}
            sel={sel}
            sort={table.sort}
            onSort={table.onSort}
          />
          <div ref={table.moreRef} aria-hidden="true" />
          {(tasks.isFetchingNextPage || done.isFetchingNextPage) && <SkeletonRows rows={3} />}
          <div ref={table.doneMoreRef} aria-hidden="true" />
        </>
      )}
    </QueryView>
  )
}
