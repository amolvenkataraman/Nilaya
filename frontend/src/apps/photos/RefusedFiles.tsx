// Files waiting in your libraries' Ingest folders that can't be opened, with why (server/apps/photos/broken.py): on
// Photos › Libraries, only when there are any. They are never deleted; the next ingest looks at each again.
import { cardClass, Icon, SettingsSection } from '@nilaya/sdk/ui'
import type { ManagedLibrary } from './libraryApi'

export function RefusedFiles({ libraries }: { libraries: ManagedLibrary[] }) {
  const files = libraries.flatMap((l) => l.refused.map((f) => ({ ...f, library: l.name, at: `${l.folder}Ingest/${f.name}` })))
  if (!files.length) return null
  return (
    <SettingsSection
      id="libs-refused"
      title="Files that can't be opened"
      description="They stay in their Ingest folder, and nothing deletes them. Copy the file there again if you have a good one, or remove it: the next ingest looks at each of them again."
    >
      <ul className={`${cardClass} m-0 max-h-96 list-none divide-y divide-border overflow-auto p-0`}>
        {files.map((f) => (
          <li key={f.at} className="flex gap-3 px-4 py-3">
            <Icon name="alert" size={16} className="mt-0.5 flex-none text-warning" />
            <div className="min-w-0">
              <div className="text-sm font-medium break-words">{f.name.split('/').pop()}</div>
              <div className="text-sm">{f.why}.</div>
              <div className="text-xs break-words text-muted">
                {f.library} · {f.at}
              </div>
            </div>
          </li>
        ))}
      </ul>
    </SettingsSection>
  )
}
