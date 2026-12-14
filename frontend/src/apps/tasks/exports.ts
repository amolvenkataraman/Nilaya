// What Tasks offers other apps (useExport('tasks', …); the contract is AppExports in the SDK): the Calendar shows
// tasks with their check and drawer, and quick-adds from its sidebar.
import { lazy } from 'react'
import { useCreateTask } from './queries'

export { TaskCheck } from './TaskCheck'
export { useSetDone, useTasks } from './queries'

/** The drawer is big: loaded when first opened (render under <Suspense>). */
export const TaskDrawer = lazy(() => import('./TaskDrawer').then((m) => ({ default: m.TaskDrawer })))

export function useQuickTask() {
  const create = useCreateTask()
  return {
    mutate: (text: string, opts?: Parameters<typeof create.mutate>[1]) => create.mutate({ quick: text }, opts),
    isPending: create.isPending,
  }
}
