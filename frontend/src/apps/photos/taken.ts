// When a photo was taken, as the clock read there. Photo files hold that wall time without a zone, and the server
// stores it in the account's zone (photofile.py), so it's read back in that zone, wherever this browser is: a photo
// from noon in Lisbon says noon at home, and still does when you look at it in Tokyo.
import { displayZone, wallParts } from '@nilaya/sdk'

/** A Date for the formatters (fmtTime, fmtDate): its local fields are the wall time in `zone` (default: the account's).
 *  It isn't the photo's instant: send the server `date_taken` itself. */
export function takenDate(iso: string, zone = displayZone()): Date {
  if (!zone) return new Date(iso)
  const w = wallParts(new Date(iso).getTime(), zone)
  return new Date(w.y, w.mo, w.d, w.h, w.mi, w.s)
}
