// Photo locations for heat maps (Photos › Map, Places, Geoguessr, location entry): one query shape, so the same
// area and filters share one cached request across pages (GET /photos/points).
import { keepPreviousData, queryOptions } from '@tanstack/react-query'
import { type Box, get, type HeatPoint, type PointFilters, realPoints } from '@nilaya/sdk'

export const photoPointsQuery = (box: Box | null, filters: PointFilters = {}) =>
  queryOptions({
    queryKey: ['photos', 'points', box, filters],
    queryFn: ({ signal }) => get<HeatPoint[]>('photos/points', { ...box!, ...filters }, signal),
    select: realPoints,
    enabled: !!box,
    staleTime: 30 * 60_000,
    placeholderData: keepPreviousData,
  })
