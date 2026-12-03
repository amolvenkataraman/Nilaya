// Leaflet map of places (on lib/map). Places are teardrop pins (status colour, category glyph, visited badge)
// drawn as divIcons whose HTML is built only from constants; popups and tooltips are built from DOM text nodes,
// never HTML strings, so place names and notes are always plain text. Nearby pins merge into count markers
// (gridCluster) until zoomed in; big sets are culled to the view. A click on the map asks placewise what's there
// (GET /places/here: the place, state and country, parks, water, airport, time zone, nearby) and outlines the
// smallest area the point is in; a search result is outlined the same way.
import { useEffect, useRef, useState } from 'react'
import { countMarker } from '../../lib/map/countMarker'
import { type Box, fmtCoords } from '../../lib/map/geo'
import { gridCluster } from '../../lib/map/gridCluster'
import { useHeatLayer } from '../../lib/map/heat'
import L from '../../lib/map/leaflet'
import type { HeatPoint } from '../../lib/map/points'
import { useLeafletMap } from '../../lib/map/useLeafletMap'
import { useViewportBox } from '../../lib/map/useViewportBox'
import { fetchHere, fetchOutline, type Here, type Pin as Place, type Suggestion } from './api'
import { placeText } from '../../lib/format'
import { MapLegend } from './MapLegend'
import { el, hereLines, pinIcon, placePopup, pop, statusLabel } from './placeMarkers'

interface Props {
  places: Place[]
  selected: string | null
  categoryLabel: (key: string) => string
  canEdit: (p: Place) => boolean
  onSelect: (id: string | null) => void
  onEdit: (p: Place) => void
  onAddAt: (lat: number, lon: number, name?: string, address?: string) => void
  suggestions?: Suggestion[]
  onSuggestion?: (s: Suggestion) => void
  /** Photo heat map points (null = layer off). */
  heat?: HeatPoint[] | null
  /** The visible box, debounced and snapped (the page fetches heat points for it). */
  onBox?: (b: Box) => void
  /** "Add place" mode: the next map click adds a place there (no popup). */
  addMode?: boolean
  /** Fly here (a search result or a suggestion); `label` set = offer "Add a place here" with that name. */
  focus?: MapFocus | null
  /** Your location (a dot on the map). */
  userPos?: { lat: number; lon: number } | null
  /** Fit these points once per new key (e.g. after an import). */
  fit?: { key: number; points: [number, number][] } | null
}

export interface MapFocus {
  key: number
  lat: number
  lon: number
  zoom?: number
  bbox?: [number, number, number, number]
  label?: string
  address?: string
  /** placewise id of a searched place: its outline is drawn. */
  id?: string
}

/** The accent colour for vector layers (suggestion rings), read from the tokens. */
function accentColour(): string {
  return getComputedStyle(document.documentElement).getPropertyValue('--app-accent').trim() || '#0f6d77'
}
const CLUSTER_PX = 44
const USER_DOT = '#2563eb'

export function PlaceMap({
  places,
  selected,
  categoryLabel,
  canEdit,
  onSelect,
  onEdit,
  onAddAt,
  suggestions,
  onSuggestion,
  heat,
  onBox,
  addMode,
  focus,
  userPos,
  fit,
}: Props) {
  const box = useRef<HTMLElement>(null)
  const layer = useRef<L.LayerGroup | null>(null)
  const markers = useRef(new Map<string, L.Marker>())
  const fitted = useRef(false)
  // Latest callbacks for Leaflet handlers created once.
  const cb = useRef({ onSelect, onEdit, onAddAt, categoryLabel, canEdit, onSuggestion, addMode })
  cb.current = { onSelect, onEdit, onAddAt, categoryLabel, canEdit, onSuggestion, addMode }
  const me = useRef<L.CircleMarker | null>(null)
  const ghosts = useRef<L.LayerGroup | null>(null)
  const [zoomTick, setZoomTick] = useState(0)
  // The selected place's popup waits for a fly to end: the fly's moveend redraws every pin (closing popups).
  const pendingPopup = useRef<string | null>(null)
  const flying = useRef(false)
  const outline = useRef<L.GeoJSON | null>(null)
  const lookup = useRef<AbortController | null>(null)

  // Canvas renderer for the vector layers (suggestions, your location); pins are cheap divIcons, and big sets
  // are culled to the view and clustered below, so the DOM stays small.
  const map = useLeafletMap(box, {
    center: [20, 0],
    zoom: 2,
    preferCanvas: true,
    onClick: ({ lat, lng }, e) => {
      if (cb.current.addMode) return cb.current.onAddAt(lat, lng)
      if (map.current) addPopup(map.current, e.latlng, lat, lng)
      cb.current.onSelect(null)
    },
  })
  const view = useViewportBox(map)
  const onBoxRef = useRef(onBox)
  onBoxRef.current = onBox
  useEffect(() => {
    if (view) onBoxRef.current?.(view)
  }, [view])
  useHeatLayer(map, heat ?? null)

  useEffect(() => {
    const m = map.current
    if (!m || !box.current) return
    layer.current = L.layerGroup().addTo(m)
    ghosts.current = L.layerGroup().addTo(m)
    // Zoom or pan: re-cluster what's in view. Zero-length moves (a focused pin's or popup's auto-pan that had
    // nothing to do still fires moveend) are skipped, so a redraw can't feed itself.
    let seen = ''
    const onMove = () => {
      const c = m.getCenter()
      const sz = m.getSize()
      const v = `${m.getZoom()}:${c.lat.toFixed(7)}:${c.lng.toFixed(7)}:${sz.x}x${sz.y}` // size: a resize widens the culled view
      if (v !== seen) {
        seen = v
        setZoomTick((t) => t + 1)
      }
    }
    m.on('moveend', onMove)
    ;(box.current as HTMLElement & { _leafletMap?: L.Map })._leafletMap = m // handle for tests (no global)
    return () => {
      m.off('moveend', onMove)
      markers.current.clear()
    }
  }, [map])

  // Redraw markers when the places or zoom change. Nearby markers cluster (pixel grid) until zoomed in.
  // biome-ignore lint/correctness/useExhaustiveDependencies: zoomTick is the trigger for a moved view
  useEffect(() => {
    const m = map.current
    const g = layer.current
    if (!m || !g) return
    // Pins are rebuilt below (selecting, panning, a popup's auto-pan and a focused pin's auto-pan all redraw):
    // hand focus, and the selected place's open popup, to the replacement pins.
    let focusedId: string | undefined
    markers.current.forEach((mk, id) => {
      if (mk.getElement() === document.activeElement) focusedId = id
    })
    const reopen = !!selected && !!markers.current.get(selected)?.isPopupOpen()
    g.clearLayers()
    markers.current.clear()
    const zoom = m.getZoom()
    // Big sets: only what's in (or near) the view gets markers; panning re-runs this.
    const inView = places.length > 300 ? m.getBounds().pad(0.35) : null
    const shown = inView ? places.filter((p) => p.id === selected || inView.contains([p.latitude, p.longitude])) : places
    const cells = gridCluster(shown, {
      latLng: (p) => [p.latitude, p.longitude],
      project: (lat, lng) => m.project([lat, lng], zoom),
      // Fewer, bigger clusters for big sets; from zoom 16 every place is its own pin.
      cellPx: zoom >= 16 ? 0 : places.length > 1000 ? CLUSTER_PX * 1.4 : CLUSTER_PX,
    })
    for (const c of cells) {
      const group = c.items
      if (group.length > 1 && !group.some((p) => p.id === selected)) {
        const mk = countMarker([c.lat, c.lng], { text: String(group.length), size: 34, title: `${group.length} places` })
        // Tooltips are built on first hover (hundreds of clusters redraw after every move).
        mk.once('mouseover', () =>
          mk
            .bindTooltip(
              el(
                'span',
                '',
                group
                  .slice(0, 5)
                  .map((p) => p.name)
                  .join(', ') + (group.length > 5 ? '…' : ''),
              ),
              { direction: 'top', offset: [0, -14] },
            )
            .openTooltip(),
        )
        mk.on('click', () => m.fitBounds(L.latLngBounds([c.south, c.west], [c.north, c.east]), { padding: [60, 60], maxZoom: 17 }))
        mk.addTo(g)
        continue
      }
      for (const p of group) {
        const on = p.id === selected
        // Marker options set title as a DOM property (not HTML); with keyboard: true the pin is a focusable role=button.
        const mk = L.marker([p.latitude, p.longitude], {
          icon: pinIcon(p.category, p.status, on),
          title: `${p.name} (${statusLabel(p.status)})`,
          alt: p.name,
          keyboard: true,
          riseOnHover: true,
          zIndexOffset: on ? 1000 : 0,
          // No pan on focus: focus is handed to the rebuilt pin after each redraw, and a pan there would fight the
          // popup's auto-pan (each move redraws). Pins outside the view are culled or flown to on select anyway.
          autoPanOnFocus: false,
        })
        // Leaflet treats string content as HTML, so tooltips and popups always get DOM nodes.
        mk.once('mouseover', () => mk.bindTooltip(el('span', '', p.name), { direction: 'top' }).openTooltip())
        mk.bindPopup(
          () =>
            placePopup(p, {
              categoryLabel: cb.current.categoryLabel,
              onDetails: () => cb.current.onSelect(p.id),
              onEdit: cb.current.canEdit(p) ? () => cb.current.onEdit(p) : undefined,
            }),
          { autoPanPadding: [24, 24] },
        )
        mk.on('click', () => cb.current.onSelect(p.id))
        mk.on('keydown', (e: L.LeafletKeyboardEvent) => {
          if (e.originalEvent.key !== 'Enter' && e.originalEvent.key !== ' ') return
          e.originalEvent.preventDefault()
          if (p.id === selected) mk.openPopup()
          else cb.current.onSelect(p.id)
        })
        mk.addTo(g)
        markers.current.set(p.id, mk)
      }
    }
    if (focusedId) markers.current.get(focusedId)?.getElement()?.focus({ preventScroll: true })
    if (reopen && selected) markers.current.get(selected)?.openPopup()
    else if (pendingPopup.current && !flying.current) {
      markers.current.get(pendingPopup.current)?.openPopup()
      pendingPopup.current = null
    }
    if (!fitted.current && places.length) {
      fitted.current = true
      m.fitBounds(L.latLngBounds(places.map((p) => [p.latitude, p.longitude] as [number, number])), { padding: [48, 48], maxZoom: 14 })
    }
  }, [places, zoomTick, selected, map])

  /** Draw a place's outline (replacing the last one); nothing when it has none. */
  function showOutline(m: L.Map, id: string | undefined, signal?: AbortSignal) {
    outline.current?.remove()
    outline.current = null
    if (!id) return
    fetchOutline(id, signal)
      .then((fc) => {
        if (signal?.aborted || !fc.features.length) return
        outline.current = L.geoJSON(fc, {
          interactive: false,
          style: { color: accentColour(), weight: 2, opacity: 0.9, fillOpacity: 0.06 },
        }).addTo(m)
      })
      .catch(() => {})
  }

  /** Popup with the coordinates (and a found name) and "Add a place here". Without a name (a click on the map)
   * it asks placewise what's there and fills in. Text nodes only. */
  function addPopup(m: L.Map, at: L.LatLngExpression, lat: number, lng: number, label?: string, address?: string) {
    lookup.current?.abort()
    const ctl = new AbortController()
    lookup.current = ctl
    const wrap = el('div', pop.wrap)
    let name = label
    let where = address
    const draw = (here?: Here, note?: string) => {
      wrap.replaceChildren()
      if (name) wrap.append(el('div', pop.title, placeText(name)))
      if (where && where !== name) wrap.append(el('div', pop.text, where))
      if (here) for (const line of hereLines(here)) wrap.append(el('div', pop.text, line))
      if (note) wrap.append(el('div', pop.meta, note))
      wrap.append(el('div', pop.meta, fmtCoords(lat, lng)))
      const add = el('button', pop.primary, 'Add a place here')
      add.type = 'button'
      add.addEventListener('click', () => {
        m.closePopup()
        cb.current.onAddAt(lat, lng, name, where)
      })
      wrap.append(add)
    }
    draw(undefined, label ? undefined : 'Finding the place…')
    const popup = L.popup({ closeButton: true, autoPanPadding: [24, 24], maxWidth: 320 })
      .setLatLng(at)
      .setContent(wrap)
    popup.on('remove', () => {
      ctl.abort()
      if (!label) showOutline(m, undefined)
    })
    popup.openOn(m)
    if (label) return
    fetchHere(lat, lng, ctl.signal)
      .then((here) => {
        if (ctl.signal.aborted) return
        name = here.place ?? here.label
        const state = here.where.find((w) => w.level === 'State')?.name
        const country = here.where.find((w) => w.level === 'Country')?.name
        where = [state, country].filter(Boolean).join(', ') || undefined
        draw(here)
        popup.update()
        const park = here.parks[0]
        const city = here.where.find((w) => w.level === 'City' && w.relation === 'within')
        showOutline(m, park?.id ?? city?.id, ctl.signal)
      })
      .catch(() => {
        if (!ctl.signal.aborted) {
          draw(undefined, "Place details aren't available right now.")
          popup.update()
        }
      })
  }

  // Crosshair while adding. A class on the element Leaflet owns (React re-rendering className would drop Leaflet's).
  useEffect(() => {
    box.current?.classList.toggle('map-crosshair', !!addMode)
    if (addMode) map.current?.closePopup()
  }, [addMode, map])

  // Fly to a search result / suggestion.
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new key is a new request to fly
  useEffect(() => {
    const m = map.current
    if (!m || !focus) return
    const [s, n, w, e] = focus.bbox ?? [0, 0, 0, 0]
    if (focus.bbox && (n - s > 0.002 || e - w > 0.002))
      m.flyToBounds(
        [
          [s, w],
          [n, e],
        ],
        { maxZoom: focus.zoom ?? 17, duration: 0.8 },
      )
    else m.flyTo([focus.lat, focus.lon], Math.max(m.getZoom(), focus.zoom ?? 16), { duration: 0.8 })
    showOutline(m, focus.id)
    if (focus.label !== undefined) {
      const t = setTimeout(() => addPopup(m, [focus.lat, focus.lon], focus.lat, focus.lon, focus.label, focus.address), 850)
      return () => clearTimeout(t)
    }
  }, [focus?.key])

  // Your location.
  useEffect(() => {
    const m = map.current
    if (!m) return
    me.current?.remove()
    me.current = null
    if (!userPos) return
    me.current = L.circleMarker([userPos.lat, userPos.lon], {
      radius: 6,
      color: '#fff',
      weight: 2,
      fillColor: USER_DOT,
      fillOpacity: 1,
      interactive: false,
    }).addTo(m)
  }, [userPos, map])

  // biome-ignore lint/correctness/useExhaustiveDependencies: fit once per new key
  useEffect(() => {
    const m = map.current
    if (!m || !fit?.points.length) return
    m.fitBounds(L.latLngBounds(fit.points), { padding: [48, 48], maxZoom: 15 })
  }, [fit?.key])

  // Photo-derived suggestions as dashed "ghost" rings.
  useEffect(() => {
    const g = ghosts.current
    if (!g) return
    g.clearLayers()
    const colour = accentColour()
    for (const sug of suggestions ?? []) {
      const mk = L.circleMarker([sug.latitude, sug.longitude], {
        radius: 8,
        color: colour,
        weight: 2,
        dashArray: '3 3',
        fillOpacity: 0.12,
        fillColor: colour,
      })
      mk.bindTooltip(el('span', '', `${sug.name}: ${sug.photos} photos on ${sug.days} days`), { direction: 'top', offset: [0, -8] })
      mk.on('click', () => cb.current.onSuggestion?.(sug))
      mk.addTo(g)
    }
  }, [suggestions])

  // Fly to the selected place and open its popup (the redraw above already gave it the selected pin).
  // biome-ignore lint/correctness/useExhaustiveDependencies: places is a trigger (a pin may arrive after selection)
  useEffect(() => {
    const m = map.current
    if (!m) return
    pendingPopup.current = null
    const mk = selected ? markers.current.get(selected) : null
    if (!selected || !mk) return
    const ll = mk.getLatLng()
    if (!m.getBounds().pad(-0.15).contains(ll) || m.getZoom() < 13) {
      // Opened by the redraw after the fly (see above), on the pin that redraw creates.
      pendingPopup.current = selected
      flying.current = true
      m.once('moveend', () => {
        flying.current = false
      })
      m.flyTo(ll, Math.max(m.getZoom(), 15), { duration: 0.6 })
    } else {
      const t = setTimeout(() => markers.current.get(selected)?.openPopup(), 0)
      return () => clearTimeout(t)
    }
  }, [selected, places, map])

  return (
    <>
      <section ref={box} className="absolute inset-0 bg-surface-2" aria-label="Map of places" />
      <MapLegend suggested={!!suggestions?.length} you={!!userPos} heat={!!heat} />
    </>
  )
}
