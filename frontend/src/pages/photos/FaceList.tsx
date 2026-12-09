// The faces in one photo, in the viewer's info panel: each cut from the photo already on screen, with your name
// for them (a link to that person) or "Who's this?" to name them (an existing person or someone new).
import { useState } from 'react'
import { Link } from 'react-router'
import type { Photo } from '../../lib/types'
import { FaceThumb } from './FaceThumb'
import { type PhotoFace, usePlaceFaces } from './people'
import { PersonPicker } from './PersonDialogs'

const item = 'flex min-w-0 items-center gap-2 rounded-full py-0.5 pr-2.5 pl-0.5 text-sm hover:bg-hover hover:no-underline'

export function FaceList({ photo, faces, onOpen }: { photo: Photo; faces: PhotoFace[]; onOpen: () => void }) {
  const [naming, setNaming] = useState<number | null>(null)
  const place = usePlaceFaces()
  const thumb = (f: PhotoFace) => (
    <FaceThumb src={photo.view_url} box={f.box} aspect={photo.aspect} className="size-8 rounded-full border border-border" lazy={false} />
  )
  return (
    <div className="-ml-0.5 flex flex-col items-start gap-1">
      {faces.map((f) =>
        f.person_id ? (
          <Link key={f.id} to={`/photos/people/${f.person_id}`} className={`${item} text-fg`} onClick={onOpen}>
            {thumb(f)}
            <span className="truncate">{f.name || 'Unnamed person'}</span>
          </Link>
        ) : (
          <button
            key={f.id}
            type="button"
            className={`${item} cursor-pointer border-0 bg-transparent text-muted`}
            onClick={() => setNaming(f.id)}
          >
            {thumb(f)}
            <span>Who's this?</span>
          </button>
        ),
      )}
      {naming !== null && (
        <PersonPicker
          title="Who's this?"
          action="This is them"
          allowNew
          pending={place.isPending}
          onPick={(t) =>
            place.mutate(
              { ids: [naming], action: 'confirm', person: 'id' in t ? t.id : null, name: 'name' in t ? t.name : '' },
              { onSuccess: () => setNaming(null) },
            )
          }
          onClose={() => setNaming(null)}
        />
      )}
    </div>
  )
}
