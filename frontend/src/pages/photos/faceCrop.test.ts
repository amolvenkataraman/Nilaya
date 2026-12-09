import { describe, expect, it } from 'vitest'
import { faceCrop } from './faceCrop'

describe('faceCrop', () => {
  it('fills a square tile with the face and some room, inside the picture', () => {
    // a 3:2 photo, face 10% wide and 15% tall at the centre: a square 27% of the height on a side
    expect(faceCrop([4500, 4250, 1000, 1500], 1.5)).toEqual({ width: '555.556%', height: '370.37%', left: '-227.778%', top: '-135.185%' })
    // a face at the corner: the square stops at the edge instead of showing what's outside
    const corner = faceCrop([0, 0, 1000, 1000], 1)
    expect([corner.left, corner.top]).toEqual(['0%', '0%'])
    // a face bigger than the picture allows: the whole height
    expect(faceCrop([0, 0, 9000, 9000], 2).height).toBe('100%')
  })
})
