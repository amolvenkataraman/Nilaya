// Where to put a photo's thumbnail so one face fills a square tile: faces are never stored as pictures, they're
// cut from the thumbnail (or the photo already on screen) by the browser, from the box the server keeps.

/** Styles for an <img> inside a square, overflow-hidden box: the face (box = x, y, w, h in 1/10000ths of the photo)
 *  centred with some room around it, kept inside the picture. `aspect` is the picture's width / height. */
export function faceCrop(box: readonly number[], aspect: number, room = 1.8) {
  const [x, y, w, h] = box.map((v) => v / 10000)
  const side = Math.min(Math.max(w * aspect, h) * room, aspect, 1) // in picture heights
  const sw = side / aspect
  const sh = side
  const clamp = (v: number, hi: number) => Math.min(Math.max(v, 0), hi)
  const left = clamp(x + w / 2 - sw / 2, 1 - sw)
  const top = clamp(y + h / 2 - sh / 2, 1 - sh)
  const pct = (v: number) => `${+(v * 100).toFixed(3)}%`
  return { width: pct(1 / sw), height: pct(1 / sh), left: pct(-left / sw), top: pct(-top / sh) }
}
