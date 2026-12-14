// Tasks: smart views, projects (tree), labels and saved views in the sidebar; list (grouped, nested
// subtasks, inline rename and subtask add), board, table, calendar and timeline layouts; natural-language
// quick add; a detail drawer (?task=<id>); bulk actions; the classic keyboard shortcuts and focus mode.
// The URL holds the state (useTasksUrl); this file wires the pieces together.
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AppShell } from '../../components/AppShell'
import { QuickAddInput } from '../../components/QuickAdd'
import { toast } from '../../components/toast'
import { SkeletonRows, useMediaQuery } from '../../components/ui'
import { startOfDay } from '../../lib/dates'
import { keys, useLabels, useMe, useOverview, useProjects, useSavedViews, useSetDone, useUpdateTask } from '../../lib/queries'
import type { Sort } from '../../lib/qs'
import { usePref } from '../../lib/storage'
import { cachedTask, fitsList } from '../../lib/taskLists'
import type { Project, SavedView, Task } from '../../lib/types'
import { bulkFilter, useBulkOps, type BulkTarget } from './bulk'
import { BulkBar } from './BulkBar'
import { useDeleteWithUndo, useHiddenTasks } from './deleteUndo'
import { groupTasks, nestTasks } from './grouping'
import { ListRow, type RowActions } from './ListRow'
import { ListView, type VItem } from './ListView'
import { ProjectMenu } from './ProjectMenu'
import { useUpdateSavedView, ViewMenu } from './SavedViews'
import { useSelection } from './selection'
import { TasksSidebar, VIEWS } from './Sidebar'
import { canEditIn, canEditTask, isTempId, projectName, projectPaths } from './task'
import { TaskDrawer } from './TaskDrawer'
import { TaskSearch } from './TaskSearch'
import { type DialogState, TasksDialogs } from './TasksDialogs'
import { TaskLayouts } from './TaskLayouts'
import { TasksHeader } from './TasksHeader'
import { filterChips, TasksToolbar } from './TasksToolbar'
import { useListData } from './useListData'
import { useListDrop } from './useListDrop'
import { useTaskCommands } from './useTaskCommands'
import { useCollapsed } from './useCollapsed'
import { useTasksUrl } from './useTasksUrl'
import { useLoadMore } from '../../lib/scroll'
import { applyPatch, meAsUser } from '../../lib/taskPatch'

/** Classes put on <body> while focus mode is on: the sidebar is AppShell's, outside this page's tree. */
const FOCUS_BODY = '[&_.app-sidebar]:hidden!'

export default function TasksPage() {
  const qc = useQueryClient()
  const overview = useOverview().data
  const [showArchived, setShowArchived] = usePref<boolean>('app.tasks.showArchived', false)
  const projects = useProjects(showArchived).data
  const views = useSavedViews().data
  const labels = useLabels().data
  const me = useMe().data
  const hidden = useHiddenTasks()
  const url = useTasksUrl(projects, overview)
  const { state, layout, update } = url
  const isList = layout === 'list'
  const isTable = layout === 'table'
  const isBoard = layout === 'board'
  const rowsLayout = isList || isTable

  const saved = views?.find((v) => v.id === state.saved)
  const project = projects?.find((p) => p.id === state.project) ?? (state.view === 'inbox' ? projects?.find((p) => p.is_inbox) : undefined)
  const projectList = !!state.project || state.view === 'inbox'
  const doneView = state.view === 'done'
  const data = useListData({
    state,
    layout,
    filters: { label: url.labelFilter, prio: url.prioMin, assignee: url.assignee },
    sortChosen: url.sortChosen,
    showCompleted: url.showCompleted,
    overview,
    saved,
    hidden,
  })
  const { params, tasks, items, open, doneList, total, doneTotal, tlItems } = data
  const showDone = url.showCompleted && !doneView

  const setDone = useSetDone()
  const updateTask = useUpdateTask()
  const ops = useBulkOps()
  const deleteLater = useDeleteWithUndo()
  const [dialog, setDialog] = useState<DialogState>(null)
  const closeDialog = () => setDialog(null)
  const [selected, setSelected] = useState<string | null>(null) // keyboard cursor
  const [editing, setEditing] = useState<string | null>(null)
  const [addingSub, setAddingSub] = useState<string | null>(null)
  const [focus, setFocus] = useState(false)
  const sel = useSelection()
  // "Select all N matching": the selection as it was when chosen; any other change drops back to ids.
  const [matching, setMatching] = useState<Set<string> | null>(null)
  const touch = useMediaQuery('(hover: none)')
  /** The board's cards in column order, as it last drew them (selection, keyboard and bulk bar use it). */
  const boardOrder = useRef<() => Task[]>(() => [])

  // A new list (or filter, or layout) starts with nothing selected, no open sections collapsed, no focus mode.
  const listId = `${state.project}|${state.view}|${state.saved}`
  const collapsed = useCollapsed(listId)
  const { clear: clearSel } = sel
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the list, its filters or the layout change
  useEffect(() => clearSel(), [listId, state.q, url.labelFilter, url.prioMin, url.assignee, layout, clearSel])
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the list changes
  useEffect(() => setSelected(null), [listId])
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the list or layout changes
  useEffect(() => {
    if (!isList) setFocus(false)
  }, [isList, listId])
  useEffect(() => {
    document.body.classList.toggle(FOCUS_BODY, focus)
    return () => document.body.classList.remove(FOCUS_BODY)
  }, [focus])

  const title = state.project
    ? (project?.name ?? 'Project')
    : state.saved
      ? (saved?.name ?? 'Saved view')
      : (VIEWS.find((v) => v.id === state.view)?.label ?? 'Tasks')
  const byId = useMemo(() => new Map((projects ?? []).map((p) => [p.id, p])), [projects])
  const pathOf = useMemo(() => projectPaths(byId), [byId])
  const nested = useMemo(() => nestTasks(projectList ? open : items), [projectList, open, items])
  const groups = useMemo(
    () =>
      groupTasks({
        view: state.view,
        items,
        roots: nested.roots,
        grouping: url.grouping,
        projectList,
        sort: state.sort,
        projectLabel: (id) => (byId.get(id)?.is_inbox ? 'Inbox' : (pathOf.get(id) ?? 'Project')),
      }),
    [items, nested, state.view, state.sort, projectList, url.grouping, pathOf, byId],
  )

  /** Row order on screen, for Shift-click ranges, Ctrl+A and j/k. */
  const order = useMemo(() => {
    const visible = (list: Task[]): Task[] =>
      list.flatMap((t) => [t, ...(collapsed.tasks.has(t.id) ? [] : visible(nested.kids.get(t.id) ?? []))])
    const flat = groups.filter((g) => !collapsed.sections.has(g.key)).flatMap((g) => (doneView ? g.items : visible(g.items)))
    return [...flat, ...(showDone ? doneList : [])].map((t) => t.id)
  }, [groups, collapsed.sections, collapsed.tasks, nested, doneView, showDone, doneList])
  const tableTasks = useMemo(
    () => (doneView ? items : [...open, ...(showDone ? doneList : [])]),
    [doneView, items, open, showDone, doneList],
  )
  const navOrder = (): string[] =>
    isTable
      ? tableTasks.map((t) => t.id)
      : isBoard
        ? boardOrder.current().map((t) => t.id)
        : layout === 'timeline'
          ? tlItems.filter((t) => t.due || t.start).map((t) => t.id)
          : order
  const taskById = useMemo(() => new Map([...items, ...doneList, ...tlItems].map((t) => [t.id, t])), [items, doneList, tlItems])
  const findTask = (id: string | null): Task | undefined => (id ? (taskById.get(id) ?? cachedTask(qc, id)) : undefined)
  const pool = isBoard ? boardOrder.current() : isTable ? tableTasks : [...items, ...doneList]
  const picked = sel.ids.size ? pool.filter((t) => sel.ids.has(t.id)) : []
  // "Select all N matching" is offered once every loaded row of the list is selected and more exist.
  const canMatch = rowsLayout && !!params && total > items.length && sel.ids.size > 0 && items.every((t) => sel.ids.has(t.id))
  const matchingOn = !!matching && matching === sel.ids && canMatch
  const bulkTarget = (ids: string[]): BulkTarget => (matchingOn && params ? { filter: bulkFilter(params), total } : ids)

  const toggle = (t: Task) => setDone.mutate({ task: t, done: !t.done })
  const openTask = (t: Task) => {
    if (isTempId(t.id)) return
    setSelected(t.id)
    update({ task: t.id })
  }
  const listKey = params ? keys.taskPages(params) : undefined

  // ---------------------------------------------------------------- quick add: context and "Added to …"
  const quickCreated = (t: Task) => {
    const body: { favorite?: boolean; assignees?: string[]; labels?: string[] } = {}
    if (state.view === 'favorites') body.favorite = true
    if (state.view === 'assigned' && me) body.assignees = [me.username]
    const extraLabels = url.labelIds.filter((id) => !t.labels.includes(id))
    if (extraLabels.length) body.labels = [...t.labels, ...extraLabels]
    if (Object.keys(body).length) updateTask.mutate({ id: t.id, body })
    const after = applyPatch(t, body, me ? [meAsUser(me)] : [])
    const fits = params && !isBoard && layout !== 'calendar' ? fitsList(after, params, me?.username) : true
    if (fits === false) {
      const p = t.project_id ? byId.get(t.project_id) : undefined
      toast.show(`Added "${t.title}" to ${p ? projectName(p) : 'a project'}`, {
        action: { label: 'Open', run: () => update({ task: t.id }) },
      })
    }
  }

  // ---------------------------------------------------------------- drag and drop (list rows)
  const canReorder =
    projectList &&
    state.sort === 'position' &&
    groups.length === 1 &&
    groups[0]?.key === 'all' &&
    !state.q &&
    !url.labelFilter &&
    !url.prioMin &&
    !url.assignee &&
    (!project || canEditIn(project))
  const drop = useListDrop({
    reorderProject: state.project ?? (state.view === 'inbox' ? (overview?.inbox_id ?? '') : ''),
    canReorder,
    groups,
    order,
    sel,
    taskById,
    byId,
    ops,
    doneView,
    today: startOfDay(new Date()),
  })

  // ---------------------------------------------------------------- keyboard (classic keys)
  useTaskCommands({
    url,
    sel,
    selected,
    setSelected,
    navOrder,
    findTask,
    setEditing,
    ops,
    bulkTarget,
    matchingOn,
    deleteLater,
    setDone,
    focus,
    setFocus,
    openHelp: () => setDialog({ kind: 'help' }),
    confirmDeleteMatching: () => setDialog({ kind: 'deleteMatching' }),
  })

  // ---------------------------------------------------------------- list rows
  // Rows are memoized (ListRow); their handlers go through this ref, so they always see the latest page state.
  const acts: RowActions = {
    sel,
    order,
    toggle,
    open: openTask,
    rename: (id) => setEditing(id),
    startDrag: drop.startDrag,
    endDrag: drop.endDrag,
    finishEdit: (t, v) => {
      setEditing(null)
      if (v && v !== t.title) updateTask.mutate({ id: t.id, body: { title: v } })
    },
    addSub: (t, folded) => {
      setAddingSub(t.id)
      if (folded) collapsed.toggleTask(t.id)
    },
    toggleCollapsed: collapsed.toggleTask,
  }
  const rowActs = useRef(acts)
  rowActs.current = acts
  const firstRoot = focus ? groups.find((g) => g.items.length && !collapsed.sections.has(g.key))?.items[0]?.id : undefined
  const renderRow = (it: Extract<VItem, { kind: 'row' }>): ReactNode => {
    const t = it.t
    const editable = canEditTask(t, me, projects) && !isTempId(t.id)
    return (
      <ListRow
        key={t.id}
        t={t}
        depth={it.depth}
        nKids={it.nKids}
        root={it.root}
        showProject={it.showProject}
        collapsed={collapsed.tasks.has(t.id)}
        project={t.project_id ? byId.get(t.project_id) : undefined}
        projectPath={t.project_id ? pathOf.get(t.project_id) : undefined}
        labels={labels}
        picked={sel.ids.has(t.id)}
        selected={sel.ids.has(t.id) || t.id === state.task || t.id === selected}
        canRename={editable && !doneView}
        canDrag={!touch && editable && !doneView && editing !== t.id}
        canAddSub={editable && !t.done && !doneView}
        editing={editing === t.id}
        touch={touch}
        nextUp={it.root && t.id === firstRoot}
        acts={rowActs}
      />
    )
  }
  // Load the next page when the end of the list comes near.
  const moreRef = useRef<HTMLDivElement>(null)
  const doneMoreRef = useRef<HTMLDivElement>(null)
  const { done } = data
  useLoadMore(moreRef, rowsLayout && !!tasks.hasNextPage && !tasks.isFetchingNextPage, () => tasks.fetchNextPage(), [items.length])
  useLoadMore(doneMoreRef, rowsLayout && !tasks.hasNextPage && !!done.hasNextPage && !done.isFetchingNextPage, () => done.fetchNextPage(), [
    doneList.length,
  ])

  const filtersActive = !!(url.labelFilter || url.prioMin || url.assignee || state.q)
  const savedDirty =
    !!saved && (!!url.labelFilter || !!url.prioMin || !!url.assignee || url.sortChosen || (!!state.q && state.q !== saved.filters.q))
  const saveView = useUpdateSavedView(params, (v) => url.reset({ saved: v.id }))
  const updateSaved = (v: SavedView) => saveView.mutate(v)
  const doneTodayN = overview?.done_today ?? 0 // "X of Y done today" (from the overview, no extra request)
  const totalOpen = doneView ? 0 : total
  // A project's done count: the done query's total when it's loaded, else the project's own count (unfiltered).
  const projectDone = doneTotal ?? (filtersActive ? null : (project?.done_count ?? null))
  const projectPct = projectDone != null && total + projectDone ? Math.round((projectDone / (total + projectDone)) * 100) : 0
  const writable = canEditIn(project)
  const progress: [number, string, string?] | undefined =
    projectList && !isBoard && layout !== 'calendar' && tasks.data && projectDone != null && total + projectDone > 0
      ? [projectPct, `${total.toLocaleString()} open · ${projectDone.toLocaleString()} done`, `${projectPct}% complete`]
      : state.view === 'today' && !state.q && tasks.data && overview && doneTodayN + totalOpen > 0
        ? [Math.round((doneTodayN / (doneTodayN + totalOpen)) * 100), `${doneTodayN} of ${doneTodayN + totalOpen} done today`]
        : undefined
  const chips = filterChips(url, labels, me?.username)

  const sidebar = (
    <TasksSidebar
      overview={overview}
      projects={projects}
      labels={labels}
      views={views}
      showArchived={showArchived}
      toggleArchived={() => setShowArchived((v) => !v)}
      active={{ view: state.view, project: state.project, saved: state.saved, inbox: !!project?.is_inbox }}
      labelFilter={url.labelFilter}
      taskDrop={drop.projectDrop}
      taskOver={drop.drag?.over ?? null}
      onView={url.goView}
      onProject={(p) => update({ project: p.id, task: null })}
      // Like the classic label page: every open task with that label (click again to clear).
      onLabel={(l) => (url.labelFilter === String(l.id) ? url.setKeys({ label: null }) : url.reset({ view: 'all', label: String(l.id) }))}
      onSaved={(v) => update({ saved: v.id, task: null })}
      openDialog={setDialog}
      onProjectDeleted={(p) => state.project === p.id && update({ view: 'today' })}
      onLabelDeleted={(l) =>
        url.labelIds.includes(String(l.id)) && url.setKeys({ label: url.labelIds.filter((x) => x !== String(l.id)).join(',') || null })
      }
      onUpdateView={savedDirty ? updateSaved : undefined}
      onViewDeleted={(v) => state.saved === v.id && update({ view: 'today' })}
    />
  )

  const navFirst = useRef<string | undefined>(undefined)
  navFirst.current = navOrder()[0]
  const commitSearch = useCallback((q: string) => update({ q }, true), [update])
  const searchEnter = useCallback(() => {
    if (navFirst.current) setSelected(navFirst.current)
  }, [])
  const topbar = (
    <div className="flex w-full items-center gap-2">
      <TaskSearch value={state.q} onCommit={commitSearch} onEnter={searchEnter} />
    </div>
  )

  const share = (p: Project) => setDialog({ kind: 'share', project: p })
  const wide = layout === 'timeline' || layout === 'calendar' || isTable
  const listProject = state.project ?? (state.view === 'inbox' ? (overview?.inbox_id ?? null) : null)
  return (
    <AppShell app="tasks" pageTitle={title} topbar={topbar} sidebar={sidebar} fullHeight>
      <div
        className={
          isBoard
            ? 'mx-auto flex h-full max-w-none flex-col px-6 pt-4 pb-3 max-md:px-3 max-md:pt-3'
            : focus
              ? 'mx-auto max-w-176 px-6 pt-8 pb-12 max-md:px-3 max-md:pb-8'
              : `mx-auto ${wide ? 'max-w-none' : 'max-w-224'} px-6 pt-4 pb-12 max-md:px-3 max-md:pt-3 max-md:pb-8`
        }
      >
        <TasksHeader
          title={title}
          project={project}
          savedView={!!saved}
          count={rowsLayout && tasks.data ? total : undefined}
          progress={progress}
          focus={focus}
          onFocus={isList ? () => setFocus((f) => !f) : undefined}
          onShare={() => project && share(project)}
          menu={
            project ? (
              <ProjectMenu
                project={project}
                trigger="header"
                onEdit={() => setDialog({ kind: 'project', project })}
                onShare={() => share(project)}
                onAddSub={() => setDialog({ kind: 'project', project: null, parent: project.id })}
                onDeleted={() => update({ view: 'today' })}
              />
            ) : saved && views ? (
              <ViewMenu
                header
                view={saved}
                views={views}
                onRename={() => setDialog({ kind: 'view', view: saved })}
                onUpdate={savedDirty ? () => updateSaved(saved) : undefined}
                onDeleted={() => update({ view: 'today' })}
              />
            ) : undefined
          }
          onHelp={() => setDialog({ kind: 'help' })}
        />

        {!focus && (
          <TasksToolbar
            url={url}
            layout={layout}
            isProject={!!state.project}
            projectList={projectList}
            labels={labels}
            me={me?.username}
            sort={params?.sort as Sort | undefined}
            chips={chips}
            canSaveView={filtersActive && !state.saved}
            canUpdateView={savedDirty && !!saved}
            updatePending={saveView.isPending}
            onSaveView={() => setDialog({ kind: 'view', view: null })}
            onUpdateView={() => saved && updateSaved(saved)}
          />
        )}

        {!doneView && (rowsLayout || layout === 'timeline' || (isBoard && writable)) && (
          // `tasks-quick` is the hook the "q" shortcut focuses.
          <div className="tasks-quick mb-2">
            <QuickAddInput
              key={(state.project ?? state.view ?? state.saved ?? '') + layout}
              projectId={listProject}
              defaultToday={state.view === 'today'}
              listKey={isBoard ? undefined : listKey} // a board add lands in its first column's list via the settle
              onCreated={quickCreated}
              placeholder={
                state.view === 'today'
                  ? 'Add a task for today…  e.g. "Call mom 5pm !3"'
                  : 'Add a task…  try "Pay rent tomorrow 5pm *bills +Home !3 every month"'
              }
            />
          </div>
        )}

        <Suspense fallback={<SkeletonRows rows={8} />}>
          {layout !== 'list' ? (
            <TaskLayouts
              layout={layout}
              data={data}
              projectId={state.project}
              listProject={listProject}
              q={state.q}
              task={state.task}
              selected={state.task ?? selected}
              labels={labels}
              hidden={hidden}
              sel={sel}
              writable={writable}
              boardOrder={boardOrder}
              table={{
                tasks: tableTasks,
                total: total + (showDone ? (doneTotal ?? 0) : 0),
                pathOf,
                sort: doneView ? undefined : (params?.sort as Sort | undefined),
                onSort: doneView ? undefined : url.setSort,
                moreRef,
                doneMoreRef,
              }}
              onOpen={openTask}
              onToggle={toggle}
            />
          ) : (
            <ListView
              title={title}
              view={state.view}
              query={{
                pending: !params || tasks.isPending,
                error: tasks.error,
                loaded: !!tasks.data,
                more: !!tasks.hasNextPage,
                fetchingMore: tasks.isFetchingNextPage,
                retry: () => tasks.refetch(),
              }}
              q={state.q}
              groups={groups}
              kids={nested.kids}
              collapsedSections={collapsed.sections}
              toggleSection={collapsed.toggleSection}
              collapsedTasks={collapsed.tasks}
              addingSub={addingSub}
              stopAddingSub={() => setAddingSub(null)}
              listKey={listKey}
              projectList={projectList}
              grouping={url.grouping}
              completed={
                showDone
                  ? {
                      shown: true,
                      rows: doneList,
                      total: doneTotal,
                      pending: done.isPending && !!data.doneParams,
                      fetchingMore: done.isFetchingNextPage,
                    }
                  : { shown: false, count: url.showCompleted ? 0 : (projectDone ?? 0) }
              }
              selecting={sel.ids.size > 0}
              drop={drop}
              renderRow={renderRow}
              moreRef={moreRef}
              doneMoreRef={doneMoreRef}
              hint={canReorder && open.length > 1 && !touch}
              onReschedule={ops.toToday}
              onShowCompleted={() => url.setKeys({ done: '1' })}
            />
          )}
        </Suspense>
      </div>
      {(rowsLayout || isBoard) && picked.length > 0 && !focus && (
        <BulkBar
          tasks={picked}
          target={bulkTarget(picked.map((t) => t.id))}
          projects={projects}
          labels={labels}
          onClear={() => {
            sel.clear()
            setMatching(null)
          }}
          matchTotal={canMatch && !matchingOn ? total : undefined}
          onMatch={() => setMatching(sel.ids)}
          onUnmatch={matchingOn ? () => setMatching(null) : undefined}
        />
      )}
      <TaskDrawer id={state.task} onClose={() => update({ task: null })} onOpen={(id) => update({ task: id })} />
      <TasksDialogs
        dialog={dialog}
        onClose={closeDialog}
        projects={projects}
        byId={byId}
        views={views}
        params={params}
        currentProject={state.project}
        matchingTotal={total}
        onDeleteMatching={() => {
          ops.remove(bulkTarget([]))
          sel.clear()
          setMatching(null)
        }}
        go={update}
      />
    </AppShell>
  )
}
