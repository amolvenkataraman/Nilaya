// A project's options menu (sidebar row and page header): edit, add a subproject, share, favourite, archive,
// delete. Non-admins see only what they may do.
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { toast } from '../../components/toast'
import { Button, Confirm, Menu, MenuItem, MenuLabel, MenuSeparator } from '../../components/ui'
import type { Project } from '../../lib/types'
import { useDeleteProject, useSaveProject } from './api'
import { sideMore } from './Labels'
import { isProjectAdmin } from './task'

export function ProjectMenu({
  project,
  onEdit,
  onDeleted,
  onShare,
  onAddSub,
  trigger,
}: {
  project: Project
  onEdit: () => void
  onDeleted: () => void
  onShare?: () => void
  onAddSub?: () => void
  trigger?: 'header'
}) {
  const save = useSaveProject()
  const remove = useDeleteProject()
  const [confirm, setConfirm] = useState(false)
  const admin = isProjectAdmin(project)
  return (
    <>
      <Menu
        align="end"
        label={`${project.name} options`}
        trigger={(p) =>
          trigger === 'header' ? (
            <Button {...p} variant="ghost" size="sm" icon aria-label="Project options" title="Project options">
              <Icon name="more" size={16} />
            </Button>
          ) : (
            <Button {...p} variant="ghost" size="sm" icon className={sideMore} aria-label={`${project.name} options`}>
              <Icon name="more" size={14} />
            </Button>
          )
        }
      >
        {(close) => {
          const act = (fn: () => void) => () => {
            close()
            fn()
          }
          return (
            <>
              {admin && (
                <MenuItem icon="edit" onClick={act(onEdit)}>
                  Edit project…
                </MenuItem>
              )}
              {admin && onAddSub && !project.is_inbox && (
                <MenuItem icon="plus" onClick={act(onAddSub)}>
                  Add subproject…
                </MenuItem>
              )}
              {onShare && !project.is_inbox && (
                <MenuItem icon="users" end={project.shared ? 'Shared' : undefined} onClick={act(onShare)}>
                  {admin ? 'Share…' : 'Members…'}
                </MenuItem>
              )}
              {admin && (
                <MenuItem icon="star" onClick={act(() => save.mutate({ id: project.id, body: { favorite: !project.favorite } }))}>
                  {project.favorite ? 'Remove from favourites' : 'Add to favourites'}
                </MenuItem>
              )}
              {admin && !project.is_inbox && (
                <MenuItem
                  icon="album"
                  onClick={act(() =>
                    save.mutate(
                      { id: project.id, body: { archived: !project.archived } },
                      { onSuccess: () => toast.show(project.archived ? `Restored "${project.name}"` : `Archived "${project.name}"`) },
                    ),
                  )}
                >
                  {project.archived ? 'Unarchive' : 'Archive'}
                </MenuItem>
              )}
              {admin && !project.is_inbox && (
                <>
                  <MenuSeparator />
                  <MenuItem icon="trash" danger onClick={act(() => setConfirm(true))}>
                    Delete project…
                  </MenuItem>
                </>
              )}
              {!admin && (!onShare || project.is_inbox) && <MenuLabel>Only admins can change this project.</MenuLabel>}
            </>
          )
        }}
      </Menu>
      <Confirm
        open={confirm}
        title={`Delete "${project.name}"?`}
        body={`Its ${project.open_count ? `${project.open_count} open ` : ''}tasks and subprojects are deleted too. This can't be undone.`}
        onConfirm={() =>
          remove.mutate(project.id, {
            onSuccess: () => {
              toast.show('Project deleted')
              onDeleted()
            },
          })
        }
        onClose={() => setConfirm(false)}
      />
    </>
  )
}
