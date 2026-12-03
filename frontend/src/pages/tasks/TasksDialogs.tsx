// The Tasks page's dialogs: one open at a time (the drawer aside), each opened from the sidebar, the header
// menus or a shortcut through `DialogState`.
import { Confirm } from '../../components/ui'
import { plural } from '../../lib/format'
import type { TaskQuery } from '../../lib/queries'
import type { Label, Project, SavedView } from '../../lib/types'
import { LabelDialog } from './Labels'
import { ProjectDialog } from './ProjectDialog'
import { ShareDialog } from './ProjectShare'
import { SaveViewDialog } from './SavedViews'
import { ShortcutsDialog } from './Shortcuts'
import type { PageChange } from './useTasksUrl'

export type DialogState =
  | { kind: 'project'; project: Project | null; parent?: string | null }
  | { kind: 'label'; label: Label | null }
  | { kind: 'share'; project: Project }
  | { kind: 'view'; view: SavedView | null }
  | { kind: 'help' }
  | { kind: 'deleteMatching' }
  | null

export function TasksDialogs({
  dialog,
  onClose,
  projects,
  byId,
  views,
  params,
  currentProject,
  matchingTotal,
  onDeleteMatching,
  go,
}: {
  dialog: DialogState
  onClose: () => void
  projects: Project[] | undefined
  byId: Map<string, Project>
  views: SavedView[] | undefined
  params: TaskQuery | null
  /** The project the page shows, if any: leaving it (sharing) sends the page to Today. */
  currentProject: string | null
  /** "Delete all N matching": how many, and what to do once confirmed. */
  matchingTotal: number
  onDeleteMatching: () => void
  go: (change: PageChange) => void
}) {
  const sharing = dialog?.kind === 'share' ? dialog.project : null
  return (
    <>
      <Confirm
        open={dialog?.kind === 'deleteMatching'}
        title={`Delete ${plural(matchingTotal, 'task')}?`}
        body="Every task matching this list is deleted, with its subtasks. This can't be undone."
        confirmLabel="Delete"
        onConfirm={onDeleteMatching}
        onClose={onClose}
      />
      <ProjectDialog
        open={dialog?.kind === 'project'}
        project={dialog?.kind === 'project' ? dialog.project : null}
        parentId={dialog?.kind === 'project' ? dialog.parent : undefined}
        projects={projects}
        onClose={onClose}
        onCreated={(p) => go({ project: p.id, task: null })}
      />
      <LabelDialog open={dialog?.kind === 'label'} label={dialog?.kind === 'label' ? dialog.label : null} onClose={onClose} />
      <ShareDialog
        // The latest copy, so the dialog follows member changes made while it's open.
        project={sharing && (byId.get(sharing.id) ?? sharing)}
        onClose={onClose}
        onLeft={() => currentProject === sharing?.id && go({ view: 'today' })}
      />
      <SaveViewDialog
        open={dialog?.kind === 'view'}
        view={dialog?.kind === 'view' ? dialog.view : undefined}
        params={params}
        position={(views?.at(-1)?.position ?? 0) + 1}
        onClose={onClose}
        onSaved={(v) => dialog?.kind === 'view' && !dialog.view && go({ saved: v.id, task: null })}
      />
      <ShortcutsDialog open={dialog?.kind === 'help'} onClose={onClose} />
    </>
  )
}
