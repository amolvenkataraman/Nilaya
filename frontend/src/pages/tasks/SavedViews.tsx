// Saved views: the dialog that saves the current list's filters as one (or renames one), each view's menu (rename,
// update, reorder, delete), "Update view", and viewFilters, what a view stores.
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { toast } from '../../components/toast'
import { Button, Confirm, Dialog, DialogCancel, Field, Input, Menu, MenuItem, MenuSeparator } from '../../components/ui'
import type { TaskQuery } from '../../lib/queries'
import type { SavedView } from '../../lib/types'
import { useOpenCount } from '../../lib/useOpenCount'
import { useDeleteView, useSaveView } from './api'
import { sideMore } from './Labels'
import { between } from './order'

interface SaveViewProps {
  open: boolean
  params: TaskQuery | null
  view?: SavedView | null
  position?: number
  onClose: () => void
  onSaved: (v: SavedView) => void
}

/** Save the current list's filters as a new view, or rename `view`. Each opening starts from the view's name. */
export function SaveViewDialog(props: SaveViewProps) {
  return <SaveViewForm key={useOpenCount(props.open)} {...props} />
}

function SaveViewForm({ open, params, view, position, onClose, onSaved }: SaveViewProps) {
  const save = useSaveView()
  const [name, setName] = useState(view?.name ?? '')
  const dirty = !save.isPending && name.trim() !== (view?.name ?? '')
  const filters = viewFilters(params)
  const submit = () => {
    const n = name.trim()
    if (!n) return
    save.mutate(view ? { id: view.id, body: { name: n } } : { body: { name: n, filters, position: position ?? 0 } }, {
      onSuccess: (v) => {
        onClose()
        onSaved(v)
      },
    })
  }
  return (
    <Dialog
      open={open}
      onClose={onClose}
      dirty={dirty}
      title={view ? 'Rename view' : 'Save view'}
      width="26rem"
      footer={
        <>
          <span className="flex-1" />
          <DialogCancel />
          <Button variant="primary" disabled={!name.trim() || save.isPending} onClick={submit}>
            {view ? 'Save' : 'Save view'}
          </Button>
        </>
      }
    >
      <form
        className="grid gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} autoFocus />
        </Field>
        {!view && (
          <p className="text-xs text-muted">
            Saves the current list, search, filters and sort:{' '}
            {Object.entries(filters)
              .map(([k, v]) => `${k}=${v}`)
              .join(', ') || 'none'}
            .
          </p>
        )}
      </form>
    </Dialog>
  )
}

/** Saved view options: rename, save the current filters into it, move up/down, delete. */
export function ViewMenu({
  view,
  views,
  onRename,
  onUpdate,
  onDeleted,
  header,
}: {
  view: SavedView
  /** Every saved view in order, for moving this one up or down. */
  views: SavedView[]
  onRename: () => void
  onUpdate?: () => void
  onDeleted?: () => void
  header?: boolean
}) {
  const i = views.findIndex((v) => v.id === view.id)
  const [before, prev, next, after] = [views[i - 2], views[i - 1], views[i + 1], views[i + 2]]
  const save = useSaveView()
  const remove = useDeleteView()
  const [confirm, setConfirm] = useState(false)
  const moveTo = (position: number) => save.mutate({ id: view.id, body: { position } })
  return (
    <>
      <Menu
        align="end"
        label={`${view.name} options`}
        trigger={(p) =>
          header ? (
            <Button {...p} variant="ghost" size="sm" icon aria-label="View options" title="View options">
              <Icon name="more" size={16} />
            </Button>
          ) : (
            <Button {...p} variant="ghost" size="sm" icon className={sideMore} aria-label={`${view.name} options`}>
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
              <MenuItem icon="edit" onClick={act(onRename)}>
                Rename…
              </MenuItem>
              {onUpdate && (
                <MenuItem icon="filter" onClick={act(onUpdate)}>
                  Save current filters to this view
                </MenuItem>
              )}
              {prev && (
                <MenuItem icon="arrowUp" onClick={act(() => moveTo(between(before?.position, prev.position)))}>
                  Move up
                </MenuItem>
              )}
              {next && (
                <MenuItem icon="arrowDown" onClick={act(() => moveTo(between(next.position, after?.position)))}>
                  Move down
                </MenuItem>
              )}
              <MenuSeparator />
              <MenuItem icon="trash" danger onClick={act(() => setConfirm(true))}>
                Delete view
              </MenuItem>
            </>
          )
        }}
      </Menu>
      <Confirm
        open={confirm}
        title={`Delete "${view.name}"?`}
        body="Only the saved filters are deleted; the tasks stay."
        onConfirm={() => remove.mutate(view.id, { onSuccess: onDeleted })}
        onClose={() => setConfirm(false)}
      />
    </>
  )
}

/** "Update view": store the list's current filters in the saved view, then show it as saved. */
export function useUpdateSavedView(params: TaskQuery | null, showSaved: (v: SavedView) => void) {
  const save = useSaveView()
  return {
    isPending: save.isPending,
    mutate: (v: SavedView) =>
      save.mutate(
        { id: v.id, body: { filters: viewFilters(params) } },
        {
          onSuccess: () => {
            toast.show('View updated')
            showSaved(v)
          },
        },
      ),
  }
}

/** The list params worth storing in a saved view (no paging, no empties). */
export function viewFilters(params: TaskQuery | null): Record<string, string | number | boolean> {
  return Object.fromEntries(Object.entries(params ?? {}).filter(([k, v]) => v !== undefined && v !== '' && k !== 'limit')) as Record<
    string,
    string | number | boolean
  >
}
