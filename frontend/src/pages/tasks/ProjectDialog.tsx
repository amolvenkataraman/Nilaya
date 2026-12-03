// Project create/edit: name, description, colour, parent, default layout and reminders (a second request, after
// the project's). Each opening remounts the form, so it starts from the project as it is now; closing with
// unsaved changes asks first.
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { IconName } from '../../components/Icon'
import { toast } from '../../components/toast'
import { Button, ColourPicker, Dialog, DialogCancel, Field, FieldGroup, Input, Segmented, Select, Textarea } from '../../components/ui'
import type { Project, ProjectReminders } from '../../lib/types'
import { projectRemindersQuery, useSaveProject, useSaveProjectReminders } from './api'
import { DEFAULT_REMINDERS, ProjectRemindersFields } from './ProjectReminders'
import { isProjectAdmin } from './task'
import { useOpenCount } from '../../lib/useOpenCount'

/** The colours projects, labels and tasks pick from (candidate for lib/colour.ts). */
export const PROJECT_COLOURS = [
  '#2563eb',
  '#0891b2',
  '#0f766e',
  '#16a34a',
  '#ca8a04',
  '#ea580c',
  '#dc2626',
  '#db2777',
  '#7c3aed',
  '#64748b',
]
type DefaultLayout = 'list' | 'board' | 'table' | 'calendar'
const LAYOUTS: { value: DefaultLayout; label: string; icon: IconName }[] = [
  { value: 'list', label: 'List', icon: 'list' },
  { value: 'board', label: 'Board', icon: 'board' },
  { value: 'table', label: 'Table', icon: 'layers' },
  { value: 'calendar', label: 'Calendar', icon: 'calendar' },
]

interface Props {
  open: boolean
  project: Project | null
  parentId?: string | null
  projects?: Project[]
  onClose: () => void
  onCreated: (p: Project) => void
}

export function ProjectDialog(props: Props) {
  return <ProjectForm key={useOpenCount(props.open)} {...props} />
}

function ProjectForm({ open, project, parentId, projects, onClose, onCreated }: Props) {
  const save = useSaveProject()
  const [name, setName] = useState(project?.name ?? '')
  const [colour, setColour] = useState(project ? project.colour : PROJECT_COLOURS[0])
  const [view, setView] = useState((project?.default_view || 'list') as DefaultLayout)
  const [description, setDescription] = useState(project?.description ?? '')
  const [parent, setParent] = useState(project?.parent_id ?? parentId ?? '')
  const [initial] = useState(() => JSON.stringify([name, colour, view, description, parent]))
  const saveReminders = useSaveProjectReminders()
  const stored = useQuery(projectRemindersQuery(project?.id ?? null)).data
  const loaded = project ? (stored ?? null) : DEFAULT_REMINDERS
  // Untouched, the fields show the list's settings as loaded (null while they load).
  const [reminders, setReminders] = useState<ProjectReminders | null>(null)
  const remindersChanged = !!reminders && JSON.stringify(reminders) !== JSON.stringify(loaded)
  const dirty = !save.isPending && (JSON.stringify([name, colour, view, description, parent]) !== initial || remindersChanged)
  // A project can't sit under itself or one of its own subprojects.
  const below = new Set<string>()
  if (project) {
    below.add(project.id)
    for (let grew = true; grew; ) {
      grew = false
      for (const p of projects ?? [])
        if (p.parent_id && below.has(p.parent_id) && !below.has(p.id)) {
          below.add(p.id)
          grew = true
        }
    }
  }
  const parents = (projects ?? []).filter((p) => !p.is_inbox && isProjectAdmin(p) && !below.has(p.id))
  const submit = () => {
    if (!name.trim()) return
    const body: Partial<Project> = { name: name.trim(), colour, default_view: view, description }
    if (!project?.is_inbox) body.parent_id = parent || null
    save.mutate(
      { id: project?.id, body },
      {
        onSuccess: (p) => {
          if (reminders && remindersChanged) saveReminders.mutate({ id: p.id, body: reminders })
          onClose()
          if (!project) onCreated(p)
          else toast.show('Project saved')
        },
      },
    )
  }
  return (
    <Dialog
      open={open}
      onClose={onClose}
      dirty={dirty}
      title={project ? 'Edit project' : parentId ? 'New subproject' : 'New project'}
      width="28rem"
      footer={
        <>
          <span className="flex-1" />
          <DialogCancel />
          <Button variant="primary" disabled={!name.trim() || save.isPending} onClick={submit}>
            {project ? 'Save' : 'Create project'}
          </Button>
        </>
      }
    >
      <form
        className="grid gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={128} autoFocus />
        </Field>
        <Field label="Description">
          <Textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={2000} />
        </Field>
        <FieldGroup label="Colour">
          <ColourPicker value={colour || null} onChange={(c) => setColour(c ?? '')} colours={PROJECT_COLOURS} none="No colour" />
        </FieldGroup>
        {!project?.is_inbox && (
          <Field label="Parent project">
            <Select value={parent} onChange={(e) => setParent(e.target.value)}>
              <option value="">No parent</option>
              {parents.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <FieldGroup label="Default layout">
          <Segmented
            label="Default layout"
            className="justify-self-start"
            value={view}
            onChange={setView}
            options={LAYOUTS.map((l) => ({ value: l.value, label: l.label, icon: l.icon }))}
          />
        </FieldGroup>
        <section className="grid gap-3 border-t border-border pt-3" aria-labelledby="project-reminders-h">
          <h3 id="project-reminders-h" className="text-sm font-semibold">
            Reminders
          </h3>
          <ProjectRemindersFields value={reminders ?? loaded} onChange={setReminders} />
        </section>
      </form>
    </Dialog>
  )
}
