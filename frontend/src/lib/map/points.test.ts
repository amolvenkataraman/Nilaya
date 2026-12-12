import { describe, expect, it } from 'vitest'
import { snapBox } from './points'

describe('snapBox', () => {
  it('wraps a view across the date line instead of cutting it at 180', () => {
    // Centred near Fiji after a world-copy pan: Leaflet's east edge is past 180.
    expect(snapBox({ south: -20, west: 170.004, north: -15, east: 190.004 })).toEqual({ south: -20, west: 170, north: -15, east: -169.99 })
    expect(snapBox({ south: -90, west: -300, north: 90, east: 300 })).toEqual({ south: -90, west: -180, north: 90, east: 180 })
    expect(snapBox({ south: 1, west: 0, north: 2, east: 180 })).toEqual({ south: 1, west: 0, north: 2, east: 180 })
  })
})
