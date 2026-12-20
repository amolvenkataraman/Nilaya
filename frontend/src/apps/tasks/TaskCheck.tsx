// The round done check of a task (its priority's colour), in task rows, the board, the drawer and, through Tasks'
// exports, the calendar's task chips. Its own small file so the calendar can use it without the rest of TaskRow.
// The class name `check` stays as a hook the Tasks page styles.
import { cn, type Task } from '@nilaya/sdk'

export function TaskCheck({ task, onToggle, size }: { task: Task; onToggle: () => void; size?: 'lg' }) {
  return (
    // biome-ignore lint/a11y/useSemanticElements: a round styled toggle; a native checkbox can't take this look without preflight tricks
    <button
      type="button"
      role="checkbox"
      aria-checked={task.done}
      aria-label={task.done ? `Mark "${task.title}" as not done` : `Complete "${task.title}"`}
      className={cn(
        'check inline-grid flex-none place-items-center rounded-full border-[1.5px] border-[color-mix(in_srgb,var(--c)_75%,transparent)] bg-transparent p-0 text-transparent transition-colors',
        'hover:bg-[color-mix(in_srgb,var(--c)_14%,transparent)] hover:text-[color-mix(in_srgb,var(--c)_80%,transparent)]',
        'aria-checked:border-(--c) aria-checked:bg-(--c) aria-checked:text-surface [&_svg]:size-2.5',
        size === 'lg' ? 'size-5' : 'size-4',
        // One colour class only: two would both set --c and the stylesheet, not this order, would pick.
        task.priority >= 20 ? '[--c:var(--app-danger)]' : task.priority >= 15 ? '[--c:var(--app-warning)]' : '[--c:var(--app-muted)]',
      )}
      onClick={(e) => {
        e.stopPropagation()
        onToggle()
      }}
      disabled={task.id.startsWith('temp-')}
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth={3.5}
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="m5 12.5 4.5 4.5L19 7.5" />
      </svg>
    </button>
  )
}
