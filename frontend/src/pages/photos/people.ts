// Photos › People: the account's own people (faces grouped in its photos; photos/api_people.py), their queries and
// the writes (name or link a contact, hide, merge, confirm or reject faces, switch faces on or off). Every write
// refreshes the people list, that person's faces and photo details (the info panel shows names).
import { queryOptions, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { get, patch, post } from '../../lib/api'
import type { Schemas } from '../../lib/types'
import { toast } from '../../components/toast'

export type People = Schemas['PhotoPeopleOut']
export type PhotoPerson = Schemas['PhotoPersonOut']
export type Face = Schemas['FaceOut']
export type PersonFace = Schemas['PersonFaceOut']
export type PhotoFace = Schemas['PhotoFaceOut']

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

/** "Mum", or "Unnamed person" until it has a name. */
export const personName = (p: { name: string }) => p.name || 'Unnamed person'

function refresh(qc: QueryClient) {
  return qc.invalidateQueries({
    predicate: (q) =>
      q.queryKey[0] === 'photos' && ['people', 'person-faces', 'person', 'details', 'search'].includes(String(q.queryKey[1])),
  })
}

export function useSwitchFaces() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (on: boolean) => post<Schemas['FacesSwitchOut']>('photos/people/switch', { on }),
    onSuccess: (r) => {
      refresh(qc)
      toast.show(r.enabled ? 'Faces are on: your photos are being looked at' : 'Faces are off, and your face data is deleted')
    },
    meta: { errorMessage: () => "Couldn't switch faces." },
  })
}

export function useUpdatePerson(id: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['PhotoPersonPatch']) => patch<PhotoPerson>(`photos/people/${id}`, body),
    onSuccess: () => refresh(qc),
    meta: { errorMessage: () => "Couldn't save this person." },
  })
}

export function useMergePerson() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, into }: { id: number; into: number }) => post<PhotoPerson>(`photos/people/${id}/merge`, { into }),
    onSuccess: (p) => {
      refresh(qc)
      toast.show(`Merged into ${personName(p)}`)
    },
    meta: { errorMessage: () => "Couldn't merge them." },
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
