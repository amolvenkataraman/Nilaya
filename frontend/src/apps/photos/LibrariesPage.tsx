// Photos › Libraries (/photos/libraries): every library you have, photo and screenshot ones apart, with its folder
// on the server and how many items it holds. A photo library's owner chooses where the screenshots that arrive in it
// go (one of their screenshot libraries, or nowhere: then nothing is checked and they stay photos). The server's
// admins add libraries here (NewLibraryDialog); the one just added is marked New and scrolled to. Each owner also sets
// how long files stay in the library's Ingest once it holds them (KeepInIngestDialog; the server's default otherwise).
// Files that couldn't be opened are listed first, for owners and editors (RefusedFiles).
// Anyone who owns or edits a library can make it this device's upload library: files dragged onto Photos go there
// (upload.ts; the choice is kept only on this device).
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'
import { cn, plural, usePref } from '@nilaya/sdk'
import {
  Button,
  cardClass,
  Chip,
  EmptyState,
  Icon,
  pageClass,
  PageHead,
  QueryView,
  Select,
  settingControl,
  SettingRow,
  SettingsSection,
  SettingValue,
  SkeletonRows,
} from '@nilaya/sdk/ui'
import { startIngest } from './actions'
import { KeepInIngestDialog } from './KeepInIngestDialog'
import { type KeepDays, type ManagedLibrary, librariesQuery, setScreenshotsTo } from './libraryApi'
import { NewLibraryDialog } from './NewLibraryDialog'
import { RefusedFiles } from './RefusedFiles'
import { UPLOAD_LIBRARY } from './upload'

/** "Family/Phone/ · 2,345 items · you're an editor". */
const line = (l: ManagedLibrary) =>
  [
    l.folder,
    plural(l.count, l.kind === 'photos' ? 'item' : 'screenshot'),
    l.role !== 'owner' && `you're ${l.role === 'editor' ? 'an editor' : 'a viewer'}`,
  ]
    .filter(Boolean)
    .join(' · ')

/** "Ingest keeps imported files 90 days (photos), 30 (videos), 30 (RAW)": the library's own days, else the server's. */
const keepLine = (l: ManagedLibrary, d: KeepDays) => {
  const days = (k: keyof KeepDays) => l.keep_in_ingest[k] ?? d[k]
  return l.kind === 'screenshots'
    ? `Ingest keeps imported files ${days('photos')} days`
    : `Ingest keeps imported files ${days('photos')} days (photos), ${days('videos')} (videos), ${days('raw')} (RAW)`
}

/** An owner's button for KeepInIngestDialog. */
const KeepButton = ({ lib, onKeep }: { lib: ManagedLibrary; onKeep: (lib: ManagedLibrary) => void }) =>
  lib.role === 'owner' ? (
    <Button
      variant="ghost"
      size="sm"
      icon
      aria-label={`How long ${lib.name}'s Ingest keeps files`}
      title="Keep in Ingest"
      onClick={() => onKeep(lib)}
    >
      <Icon name="clock" size={14} />
    </Button>
  ) : null

/** Owners' and editors' button making this library the one this device's uploads go to (or saying it is). */
const UploadHere = ({ lib, upload, onUpload }: { lib: ManagedLibrary; upload: number; onUpload: (id: number) => void }) =>
  lib.role === 'viewer' ? null : lib.id === upload ? (
    <Chip tone="success" size="xs" title="Files dragged onto Photos on this device go here">
      Uploads here
    </Chip>
  ) : (
    <Button
      variant="ghost"
      size="sm"
      icon
      aria-label={`Upload into ${lib.name} from this device`}
      title="Upload here from this device"
      onClick={() => onUpload(lib.id)}
    >
      <Icon name="upload" size={14} />
    </Button>
  )

/** A row's label: the library's name, marked when it was just added (and scrolled to: LibrariesPage). */
const label = (lib: ManagedLibrary, added: boolean): ReactNode => (
  <span id={`lib-${lib.id}`} className="flex scroll-mt-20 items-center gap-2">
    {lib.name}
    {added && (
      <Chip tone="success" size="xs">
        New
      </Chip>
    )}
  </span>
)

/** A photo library's row: where its screenshots go (a select for its owner, the answer for anyone else). */
function PhotoLibraryRow({
  lib,
  shots,
  all,
  added,
  defaults,
  onKeep,
  upload,
  onUpload,
}: {
  lib: ManagedLibrary
  shots: ManagedLibrary[]
  all: ManagedLibrary[]
  added: boolean
  defaults: KeepDays
  onKeep: (lib: ManagedLibrary) => void
  upload: number
  onUpload: (id: number) => void
}) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const id = `lib-${lib.id}-shots`
  // Yours to send them to: screenshot libraries you own or edit (the current one stays listed whatever it is).
  const targets = shots.filter((s) => s.role !== 'viewer' || s.id === lib.screenshots_to)
  const current = all.find((s) => s.id === lib.screenshots_to)
  return (
    <SettingRow
      label={label(lib, added)}
      hint={
        <>
          {line(lib)}
          <br />
          {keepLine(lib, defaults)}
        </>
      }
      htmlFor={lib.role === 'owner' && targets.length > 0 ? id : undefined}
    >
      <span className="flex items-center gap-1.5">
        {lib.role === 'owner' && targets.length > 0 ? (
          <Select
            id={id}
            {...settingControl}
            value={lib.screenshots_to ?? ''}
            disabled={busy}
            aria-label={`Where screenshots in ${lib.name} go`}
            onChange={(e) => {
              const target = targets.find((s) => s.id === Number(e.target.value)) ?? null
              setBusy(true)
              setScreenshotsTo(qc, lib, target).finally(() => setBusy(false))
            }}
          >
            <option value="">Screenshots stay photos</option>
            {targets.map((s) => (
              <option key={s.id} value={s.id}>
                Screenshots go to {s.name}
              </option>
            ))}
          </Select>
        ) : (
          <SettingValue>
            {current
              ? `Screenshots go to ${current.name}`
              : lib.screenshots_to
                ? "Screenshots go to the owner's screenshot library"
                : 'Screenshots stay photos'}
          </SettingValue>
        )}
        <UploadHere lib={lib} upload={upload} onUpload={onUpload} />
        <KeepButton lib={lib} onKeep={onKeep} />
      </span>
    </SettingRow>
  )
}

function ScreenshotLibraryRow({
  lib,
  photos,
  added,
  defaults,
  onKeep,
  upload,
  onUpload,
}: {
  lib: ManagedLibrary
  photos: ManagedLibrary[]
  added: boolean
  defaults: KeepDays
  onKeep: (lib: ManagedLibrary) => void
  upload: number
  onUpload: (id: number) => void
}) {
  const from = photos.filter((p) => p.screenshots_to === lib.id).map((p) => p.name)
  return (
    <SettingRow
      label={label(lib, added)}
      hint={
        <>
          {line(lib)}
          <br />
          {keepLine(lib, defaults)}
        </>
      }
    >
      <span className="flex items-center gap-1.5">
        <SettingValue>{from.length ? `Screenshots from ${from.join(', ')}` : 'Only from its own Ingest folder'}</SettingValue>
        <UploadHere lib={lib} upload={upload} onUpload={onUpload} />
        <KeepButton lib={lib} onKeep={onKeep} />
      </span>
    </SettingRow>
  )
}

const empty = (text: string) => <p className="m-0 px-4 py-3 text-sm text-muted">{text}</p>

export function LibrariesPage() {
  const qc = useQueryClient()
  const q = useQuery(librariesQuery)
  const [adding, setAdding] = useState(false)
  const [added, setAdded] = useState<number | null>(null) // the library just added
  const [keeping, setKeeping] = useState<ManagedLibrary | null>(null) // KeepInIngestDialog's library
  const [upload, setUpload] = usePref(UPLOAD_LIBRARY, 0) // this device's upload library
  const base = q.data?.base
  const all = q.data?.libraries ?? []
  const canIngest = all.some((l) => l.role !== 'viewer')
  const listed = all.some((l) => l.id === added) // once the refreshed list has it
  useEffect(() => {
    if (listed) document.getElementById(`lib-${added}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [added, listed])
  return (
    <div className={pageClass()}>
      <PageHead
        title="Libraries"
        sub="Folders on the server that hold your photos and screenshots. New files arrive in each one's Ingest folder."
      >
        {canIngest && (
          <Button
            size="sm"
            onClick={() => startIngest(qc)}
            title="Import new files from the Ingest folders of every library you own or edit"
          >
            <Icon name="refresh" size={14} />
            Ingest now
          </Button>
        )}
        {base && (
          <Button size="sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size={14} />
            New library
          </Button>
        )}
      </PageHead>
      <QueryView
        query={q}
        skeleton={
          <div className={cardClass}>
            <SkeletonRows rows={4} />
          </div>
        }
      >
        {(d) => {
          const photos = d.libraries.filter((l) => l.kind === 'photos')
          const shots = d.libraries.filter((l) => l.kind === 'screenshots')
          if (!d.libraries.length)
            return (
              <EmptyState
                icon="folder"
                className={cn(cardClass, 'py-10')}
                action={
                  base && (
                    <Button variant="primary" size="sm" onClick={() => setAdding(true)}>
                      <Icon name="plus" size={14} />
                      New library
                    </Button>
                  )
                }
              >
                {base
                  ? 'No libraries yet. A library is a folder on the server for photos or screenshots: add the first one.'
                  : "You don't have any libraries yet. The server's admin can add one, or share theirs with you."}
              </EmptyState>
            )
          return (
            <>
              <RefusedFiles libraries={d.libraries} />
              <SettingsSection
                id="libs-photos"
                title="Photo libraries"
                description={
                  photos.some((l) => l.role === 'owner')
                    ? 'Screenshots that arrive in a photo library go to the screenshot library you choose; ones that only look like screenshots are listed for you to check. With none chosen, nothing is checked.'
                    : "Each library's owner chooses where the screenshots that arrive in it go."
                }
              >
                <div className={cardClass}>
                  {photos.length
                    ? photos.map((l) => (
                        <PhotoLibraryRow
                          key={l.id}
                          lib={l}
                          shots={shots}
                          all={d.libraries}
                          added={l.id === added}
                          defaults={d.keep_defaults}
                          onKeep={setKeeping}
                          upload={upload}
                          onUpload={setUpload}
                        />
                      ))
                    : empty('No photo libraries yet.')}
                </div>
              </SettingsSection>
              <SettingsSection
                id="libs-screenshots"
                title="Screenshot libraries"
                description="Screenshots and screen recordings, kept apart from photos (Photos › Screenshots)."
              >
                <div className={cardClass}>
                  {shots.length
                    ? shots.map((l) => (
                        <ScreenshotLibraryRow
                          key={l.id}
                          lib={l}
                          photos={photos}
                          added={l.id === added}
                          defaults={d.keep_defaults}
                          onKeep={setKeeping}
                          upload={upload}
                          onUpload={setUpload}
                        />
                      ))
                    : empty(
                        base
                          ? 'No screenshot libraries yet. Add one with New library.'
                          : "You don't have a screenshot library. The server's admin can add one.",
                      )}
                </div>
              </SettingsSection>
            </>
          )
        }}
      </QueryView>
      {keeping && q.data && <KeepInIngestDialog lib={keeping} defaults={q.data.keep_defaults} onClose={() => setKeeping(null)} />}
      {adding && base && (
        <NewLibraryDialog
          base={base}
          targets={all.filter((l) => l.kind === 'screenshots' && l.role !== 'viewer')}
          onClose={() => setAdding(false)}
          onAdded={(lib) => setAdded(lib.id)}
        />
      )}
    </div>
  )
}
