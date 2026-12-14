// The task drawer's property list: project, status, due and start, priority, labels, assignees, repeat,
// reminders, colour, progress and time spent. Each saves on change; view-only tasks show it disabled.
import { Icon } from '../../components/Icon'
import { toast } from '../../components/toast'
import { cn } from '../../lib/cn'
import { useLabels, useMoveTask, useProjects } from '../../lib/queries'
import type { TaskDetail, TaskPatch } from '../../lib/types'
import { DateField } from './DateField'
import { AssigneesField, LabelsField, StatusField, TimeSpentField } from './Fields'
import { PRIORITY_OPTIONS } from './priority'
import { PALETTE_HEX, PALETTE_NAMES } from '../../lib/colour'
import { ghostSelect } from './propField'
import { RemindersField } from './RemindersField'
import { RepeatField } from './RepeatField'
import { canEditIn, projectName } from './task'

const swatch = 'grid size-5 place-items-center rounded-full border-0 text-white'
const swatchOn = 'shadow-[0_0_0_2px_var(--app-surface),0_0_0_4px_var(--app-fg)]'

export function TaskProperties({ task, canEdit, save }: { task: TaskDetail; canEdit: boolean; save: (body: TaskPatch) => void }) {
  const projects = useProjects().data
  const labels = useLabels().data
  const move = useMoveTask()
  return (
    <fieldset className="m-0 min-w-0 border-0 p-0" disabled={!canEdit}>
      <dl
        className={cn(
          'm-0 grid grid-cols-[6.5rem_minmax(0,1fr)] items-start gap-x-3 gap-y-1 max-md:grid-cols-[5.5rem_minmax(0,1fr)]',
          '[&>dt]:flex [&>dt]:h-8 [&>dt]:items-center [&>dt]:gap-1.5 [&>dt]:text-xs [&>dt]:text-muted',
          '[&>dd]:m-0 [&>dd]:flex [&>dd]:min-h-8 [&>dd]:flex-wrap [&>dd]:items-center [&>dd]:gap-1',
        )}
      >
        <dt>
          <Icon name="folder" size={14} />
          Project
        </dt>
        <dd>
          <select
            className={ghostSelect}
            value={task.project_id ?? ''}
            aria-label="Project"
            onChange={(e) =>
              move.mutate(
                { id: task.id, project_id: e.target.value, bucket_id: null },
                { onSuccess: () => toast.show(`Moved to ${projects?.find((p) => p.id === e.target.value)?.name ?? 'project'}`) },
              )
            }
          >
            {projects
              ?.filter((p) => (!p.archived && canEditIn(p)) || p.id === task.project_id)
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {projectName(p)}
                </option>
              ))}
          </select>
        </dd>

        <StatusField task={task} />

        <dt>
          <Icon name="calendar" size={14} />
          Due
        </dt>
        <dd>
          <DateField task={task} field="due" save={save} />
        </dd>

        <dt>
          <Icon name="play" size={14} />
          Start
        </dt>
        <dd>
          <DateField task={task} field="start" save={save} />
        </dd>

        <dt>
          <Icon name="flag" size={14} />
          Priority
        </dt>
        <dd>
          {/* Segmented's look, with the level's colour on the chosen high/urgent. */}
          {/* biome-ignore lint/a11y/useSemanticElements: a segmented control, like the shared Segmented */}
          <div
            role="group"
            aria-label="Priority"
            className="inline-flex flex-wrap gap-0.5 rounded-sm border border-border bg-surface-2 p-0.5"
          >
            {PRIORITY_OPTIONS.map((p) => {
              const on = task.priority === p.value
              return (
                <button
                  key={p.value}
                  type="button"
                  aria-pressed={on}
                  onClick={() => save({ priority: p.value })}
                  className={cn(
                    'inline-flex h-6.5 items-center rounded-xs border-0 px-2.5 text-xs font-medium',
                    on
                      ? [
                          'bg-surface shadow-[0_1px_2px_rgba(16,24,40,0.08),0_0_0_1px_var(--app-border)]',
                          p.value === 20 ? 'text-danger' : p.value === 15 ? 'text-warning' : 'text-fg',
                        ]
                      : 'bg-transparent text-muted hover:text-fg',
                  )}
                >
                  {p.label}
                </button>
              )
            })}
          </div>
        </dd>

        <dt>
          <Icon name="tag" size={14} />
          Labels
        </dt>
        <dd>
          <LabelsField task={task} labels={labels} save={save} />
        </dd>

        <dt>
          <Icon name="users" size={14} />
          Assignees
        </dt>
        <dd>
          <AssigneesField task={task} save={save} />
        </dd>

        <dt>
          <Icon name="repeat" size={14} />
          Repeat
        </dt>
        <dd>
          <RepeatField task={task} save={save} />
        </dd>

        <dt>
          <Icon name="bell" size={14} />
          Reminders
        </dt>
        <dd>
          <RemindersField task={task} save={save} />
        </dd>

        <dt>
          <Icon name="palette" size={14} />
          Colour
        </dt>
        {/* Smaller than the shared ColourPicker, to keep the property list dense. */}
        <dd className="gap-1.25!">
          <button
            type="button"
            className={cn(swatch, 'bg-surface text-muted shadow-[inset_0_0_0_1px_var(--app-border)]', !task.colour && swatchOn)}
            aria-pressed={!task.colour}
            aria-label="No colour"
            onClick={() => save({ colour: '' })}
          >
            {!task.colour && <Icon name="check" size={11} />}
          </button>
          {PALETTE_HEX.map((c) => (
            <button
              key={c}
              type="button"
              className={cn(swatch, task.colour === c && swatchOn)}
              aria-pressed={task.colour === c}
              aria-label={PALETTE_NAMES[c]}
              style={{ background: c }}
              onClick={() => save({ colour: c })}
            >
              {task.colour === c && <Icon name="check" size={11} />}
            </button>
          ))}
        </dd>

        <dt>
          <Icon name="chart" size={14} />
          Progress
        </dt>
        <dd>
          <input
            type="range"
            className="max-w-48 flex-1 accent-accent"
            min={0}
            max={100}
            step={5}
            defaultValue={task.percent}
            key={task.percent}
            aria-label="Percent done"
            onInput={(e) => {
              const out = e.currentTarget.nextElementSibling
              if (out) out.textContent = `${e.currentTarget.value}%`
            }}
            onPointerUp={(e) => save({ percent: Number(e.currentTarget.value) })}
            onKeyUp={(e) => save({ percent: Number(e.currentTarget.value) })}
          />
          <span className="text-sm tabular-nums">{task.percent}%</span>
        </dd>

        <dt>
          <Icon name="clock" size={14} />
          Time spent
        </dt>
        <dd>
          <TimeSpentField task={task} save={save} />
        </dd>
      </dl>
    </fieldset>
  )
}
