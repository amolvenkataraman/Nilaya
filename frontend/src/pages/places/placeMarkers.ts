// The places map's markers and popups: teardrop pin divIcons whose HTML is built only from constants, and
// popups built from DOM text nodes, never HTML strings, so place names and notes always stay plain text.
import { buttonClass } from '../../components/ui'
import { fmtTime } from '../../lib/dates'
import { iconMarkup } from '../../lib/favicon'
import L from '../../lib/map/leaflet'
import { directionsUrl } from '../../lib/map/geo'
import { categoryIcon, type Here, type Pin as Place, type PlaceStatus, STATUSES, stars } from './api'
import { placeText } from '../../lib/format'

/** Teardrop outline on a 28x36 box (the classic map's shape); the tip is at (14, 35). */
export const PIN_PATH = 'M14 1C6.8 1 1 6.7 1 13.7 1 23.2 14 35 14 35s13-11.8 13-21.3C27 6.7 21.2 1 14 1z'
const glyph = (inner: string) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${inner}</svg>`
const DOT = '<circle cx="12" cy="12" r="3.5" fill="currentColor" stroke="none"/>'
export const statusLabel = (s: PlaceStatus) => STATUSES.find((x) => x.key === s)?.label ?? 'Saved'

/** One divIcon per (category, status, selected), built once: the HTML is constants only (Icon path data and
 *  fixed class names from lib/map/map.css; unknown categories get a dot), so no place text reaches innerHTML. */
const pinIcons = new Map<string, L.DivIcon>()
export function pinIcon(category: string, st: PlaceStatus, selected: boolean): L.DivIcon {
  const name = categoryIcon(category)
  const key = `${name ?? ''}|${st}|${selected ? 1 : 0}`
  let icon = pinIcons.get(key)
  if (!icon) {
    const badge = st === 'visited' ? `<span class="map-pin-badge">${glyph(iconMarkup('check'))}</span>` : ''
    icon = L.divIcon({
      className: 'map-pin-icon',
      html:
        `<div class="map-pin st-${st}${selected ? ' is-selected' : ''}"><svg class="map-pin-shape" viewBox="0 0 28 36" aria-hidden="true" focusable="false"><path d="${PIN_PATH}"/></svg>` +
        `<span class="map-pin-glyph">${glyph(name ? iconMarkup(name) : DOT)}</span>${badge}</div>`,
      iconSize: [28, 36],
      iconAnchor: [14, 35],
      tooltipAnchor: [0, -30],
      popupAnchor: [0, -32],
    })
    pinIcons.set(key, icon)
  }
  return icon
}

export function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag)
  e.className = cls
  if (text !== undefined) e.textContent = text
  return e
}
// Popup content classes. `.leaflet-container a` colours links, so the Directions button restates its colour.
export const pop = {
  wrap: 'grid gap-1',
  title: 'pr-4 text-sm font-semibold [overflow-wrap:anywhere]',
  meta: 'text-xs text-muted',
  text: 'text-xs whitespace-pre-line [overflow-wrap:anywhere]',
  actions: 'mt-1.5 flex gap-1.5',
  button: buttonClass({ size: 'sm', className: 'text-fg! hover:no-underline' }),
  primary: buttonClass({ size: 'sm', variant: 'primary', className: 'text-accent-fg!' }),
}

/** What a map click learned, as short lines: parks, water, airport, local time, nearby. */
export function hereLines(h: Here): string[] {
  const out: string[] = []
  const extraParks = h.parks.map((p) => p.name).filter((n) => n && !(h.place ?? '').includes(n))
  if (extraParks.length) out.push(`In ${extraParks.map(placeText).join(', ')}`)
  if (h.water) out.push(`${h.water.relation === 'near' ? 'Near' : 'On'} ${h.water.name}`)
  if (h.airport) out.push(`At ${h.airport.name}`)
  if (h.tz) {
    out.push(`${fmtTime(new Date(), h.tz)} local time · ${h.tz.replace(/_/g, ' ')}`)
  }
  const near = h.nearby.filter((n) => n.kind !== 'locality').slice(0, 3)
  if (near.length) out.push(`Nearby: ${near.map((n) => n.name).join(', ')}`)
  return out
}

/** A saved place's popup: name; category, status and rating; address, description, notes; Details,
 *  Directions and (when allowed) Edit. */
export function placePopup(
  p: Place,
  { categoryLabel, onDetails, onEdit }: { categoryLabel: (key: string) => string; onDetails: () => void; onEdit?: () => void },
): HTMLElement {
  const wrap = el('div', pop.wrap)
  wrap.append(el('div', pop.title, p.name))
  const st =
    p.status === 'visited' ? `Visited${p.visited_on ? ` ${p.visited_on}` : ''}` : p.status === 'want_to_go' ? 'Want to go' : 'Saved'
  const meta = [categoryLabel(p.category), st, stars(p.rating)].filter(Boolean).join(' · ')
  if (meta) wrap.append(el('div', pop.meta, meta))
  if (p.address) wrap.append(el('div', pop.text, p.address))
  if (p.description) wrap.append(el('div', pop.text, p.description))
  if (p.notes) wrap.append(el('div', pop.meta, p.notes))
  const details = el('button', pop.button, 'Details')
  details.type = 'button'
  details.addEventListener('click', onDetails)
  const actions = el('div', pop.actions)
  const dir = el('a', pop.button, 'Directions')
  dir.href = directionsUrl(p.latitude, p.longitude)
  dir.target = '_blank'
  dir.rel = 'noopener noreferrer'
  actions.append(details, dir)
  if (onEdit) {
    const edit = el('button', pop.button, 'Edit')
    edit.type = 'button'
    edit.addEventListener('click', onEdit)
    actions.append(edit)
  }
  wrap.append(actions)
  return wrap
}
