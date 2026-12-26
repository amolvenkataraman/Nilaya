import { expect, it } from 'vitest'
import { patchPhotos } from './patchPhotos'

it('changes only the photos asked for and keeps the rest as they were', () => {
  const photo = (id: string) => ({ id, favourite: false })
  const stream = { pages: [{ items: [photo('a'), photo('b')] }, { items: [photo('c')] }], pageParams: [{}] }
  const next = patchPhotos(stream, new Set(['b']), { favourite: true }) as typeof stream
  expect(next.pages[0].items).toEqual([photo('a'), { id: 'b', favourite: true }])
  expect(next.pages[0].items[0]).toBe(stream.pages[0].items[0])
  expect(next.pages[1]).toBe(stream.pages[1])
  expect(patchPhotos(stream, new Set(['z']), { favourite: true })).toBe(stream)
})
