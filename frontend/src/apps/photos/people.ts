// Photos › Browse › People: the account's own people (faces grouped in its photos; photos/api_people.py), their
// queries and the writes (name, link a contact, hide or merge people, tell two apart; confirm, reject, hide or show
// faces; a library's face scanning). Every write refreshes the people list, that person's faces and photo details
// (the info panel shows names).
import { queryOptions, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { get, type Library, patch, type PhotoPage, post, type Schemas, toast } from '@nilaya/sdk'

export type People = Schemas['PhotoPeopleOut']
export type FacePerson = Schemas['FacePersonOut']
export type Face = Schemas['FaceOut']
export type PersonFace = Schemas['PersonFaceOut']
export type PhotoFace = Schemas['PhotoFaceOut']
export type SamePerson = Schemas['SamePersonOut']

/** Where your people are listed. */
export const PEOPLE = '/photos/browse?tab=people'

export const peopleQuery = queryOptions({
  queryKey: ['photos', 'people'],
  queryFn: ({ signal }) => get<People>('photos/people', undefined, signal),
  staleTime: 5 * 60_000,
})
export const usePeople = () => useQuery(peopleQuery)

export const personFacesQuery = (id: number) =>
  queryOptions({
    queryKey: ['photos', 'person-faces', id],
    queryFn: ({ signal }) => get<PersonFace[]>(`photos/people/${id}/faces`, undefined, signal),
  })

export const hiddenFacesQuery = queryOptions({
  queryKey: ['photos', 'person-faces', 'hidden'],
  queryFn: ({ signal }) => get<Face[]>('photos/people/hidden-faces', undefined, signal),
})

/** "Mum", or "Unnamed person" until it has a name. */
export const personName = (p: { name: string }) => p.name || 'Unnamed person'

/** Of people to merge, the one kept by default: named, shown, then the one with most faces. */
export function keeper(people: FacePerson[]) {
  const weight = (p: FacePerson) => (p.name ? 2 : 0) + (p.hidden ? 0 : 1)
  return people.reduce((k, p) => (weight(p) > weight(k) || (weight(p) === weight(k) && p.faces > k.faces) ? p : k))
}

/** Faces placed with nobody (hidden, or shown again). */
export const NOBODY = { person: null, name: '' } as const
/** Faces placed with someone picked in a PersonPicker: one of your people, or someone new by this name. */
export const faceTarget = (t: { id: number } | { name: string }) =>
  'id' in t ? { person: t.id, name: '' } : { person: null, name: t.name }

/** A person's latest photos (a contact's card shows them). */
export const latestPhotosQuery = (id: number, limit: number) =>
  queryOptions({
    queryKey: ['photos', 'person', id, 'latest'],
    queryFn: ({ signal }) => get<PhotoPage>(`photos/people/${id}/photos`, { limit }, signal),
    staleTime: 5 * 60_000,
  })

/** A contact's latest photos, when the contact is linked to one of your people (Contacts shows them, through Photos'
 *  exports). Nothing is fetched for a contact that isn't linked. */
export function useContactPhotos(contactId: string, limit: number) {
  const person = usePeople().data?.people.find((p) => p.contact_ref === contactId)
  const photos = useQuery({ ...latestPhotosQuery(person?.id ?? 0, limit), enabled: !!person }).data
  return { person, photos: photos?.items ?? [] }
}

function refresh(qc: QueryClient) {
  return qc.invalidateQueries({
    predicate: (q) =>
      q.queryKey[0] === 'photos' && ['people', 'person-faces', 'person', 'details', 'search'].includes(String(q.queryKey[1])),
  })
}

/** A library's face scanning (its owners and editors): off deletes the faces found in it. */
export function useLibraryFaces() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, faces }: { id: number; faces: boolean }) =>
      patch<Pick<Library, 'id' | 'visible' | 'faces'>>(`photos/libraries/${id}`, { faces }),
    onSuccess: (_r, { faces }) => {
      refresh(qc)
      qc.invalidateQueries({ queryKey: ['photos', 'libraries'] })
      toast.show(faces ? 'Faces will be looked for in this library' : 'Faces are no longer looked for in this library')
    },
    meta: { errorMessage: () => "Couldn't switch face scanning." },
  })
}

export function useUpdatePerson(id: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['FacePersonPatch']) => patch<FacePerson>(`photos/people/${id}`, body),
    onSuccess: () => refresh(qc),
    meta: { errorMessage: () => "Couldn't save this person." },
  })
}

/** Merge `people` into `into` (kept: its name, contact and cover stay). */
export function useMergePeople() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['PeopleMergeIn']) => post<FacePerson>('photos/people/merge', body),
    onSuccess: (p) => {
      refresh(qc)
      toast.show(`Merged into ${personName(p)}`)
    },
    meta: { errorMessage: () => "Couldn't merge them." },
  })
}

/** "No" to "Same person?": these two are never suggested again. */
export function useNotSame() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ a, b }: { a: number; b: number }) => post<void>(`photos/people/${a}/not-same`, { other: b }),
    onSuccess: () => refresh(qc),
    meta: { errorMessage: () => "Couldn't save that." },
  })
}

export function usePlaceFaces() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['FacesIn']) => post<Schemas['PlacedOut']>('photos/people/faces', body),
    onSuccess: () => refresh(qc),
    meta: { errorMessage: () => "Couldn't change those faces." },
  })
}
