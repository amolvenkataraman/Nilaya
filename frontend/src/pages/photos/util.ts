import { wrapLngs } from '../../lib/map/geo'

/** The timeline filtered to a map area (GET /photos/timeline?north=&south=&east=&west=), longitudes wrapped (wrapLngs). */
export function photosInArea(north: number, south: number, east: number, west: number): string {
  const [w, e] = wrapLngs(west, east)
  const r = (v: number) => v.toFixed(5)
  return `/photos?north=${r(Math.min(90, north))}&south=${r(Math.max(-90, south))}&east=${r(e)}&west=${r(w)}`
}
