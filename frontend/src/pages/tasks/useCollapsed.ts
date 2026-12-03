// What the list layout has folded: its sections (per list: a new list starts unfolded) and rows' subtasks
// (remembered on this device, the newest 500).
import { useEffect, useMemo, useState } from 'react'
import { usePref } from '../../lib/storage'

const COLLAPSED_TASKS = 'app.tasks.collapsedTasks'

const flip = <T>(set: Set<T>, item: T): Set<T> => {
  const next = new Set(set)
  if (!next.delete(item)) next.add(item)
  return next
}

export function useCollapsed(listId: string) {
  const [sections, setSections] = useState<Set<string>>(() => new Set())
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the list changes
  useEffect(() => setSections(new Set()), [listId])
  const [taskIds, setTaskIds] = usePref<string[]>(COLLAPSED_TASKS, [])
  const tasks = useMemo(() => new Set(taskIds), [taskIds])
  return {
    sections,
    tasks,
    toggleSection: (key: string) => setSections((s) => flip(s, key)),
    toggleTask: (id: string) => setTaskIds((list) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id].slice(-500))),
  }
}
