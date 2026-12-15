// An element's size, kept current: the one ResizeObserver hook (charts, photo grids, the month view).
import { useLayoutEffect, useState } from 'react'

/** Width and height of an element in whole CSS pixels, kept current with a ResizeObserver. A callback ref, so it follows
 *  the element when it's swapped (table view and back). */
export function useSize<T extends HTMLElement>() {
  const [el, ref] = useState<T | null>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  useLayoutEffect(() => {
    if (!el) return
    const set = (w: number, h: number) =>
      setSize((s) => (s.w === Math.floor(w) && s.h === Math.floor(h) ? s : { w: Math.floor(w), h: Math.floor(h) }))
    const r = el.getBoundingClientRect()
    set(r.width, r.height)
    const ro = new ResizeObserver(([e]) => set(e.contentRect.width, e.contentRect.height))
    ro.observe(el)
    return () => ro.disconnect()
  }, [el])
  return [ref, size] as const
}
