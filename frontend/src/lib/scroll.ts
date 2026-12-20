// The page's scroller and infinite lists: one way to load the next page as the end comes into view.
import { type RefObject, useEffect, useRef } from 'react'
import type { UseInfiniteQueryResult } from '@tanstack/react-query'

/** The element pages scroll in (the shell's #content), or null before the shell has rendered. */
export const pageScroller = (): HTMLElement | null => document.getElementById('content')

/** Calls `load` while `active` and `ref` is within ~1.5 screens of the page scroller's viewport. `deps` re-arm
 *  the observer (e.g. the item count, in case the end is still in view after a page arrives). */
export function useLoadMore(ref: RefObject<HTMLElement | null>, active: boolean, load: () => void, deps: unknown[] = []) {
  const fn = useRef(load)
  fn.current = load
  useEffect(() => {
    const el = ref.current
    if (!el || !active) return
    const io = new IntersectionObserver((es) => es.some((e) => e.isIntersecting) && fn.current(), {
      root: pageScroller(),
      rootMargin: '150% 0px',
    })
    io.observe(el)
    return () => io.disconnect()
  }, [ref, active, ...deps])
}

type Pages = Pick<UseInfiniteQueryResult, 'hasNextPage' | 'isFetchingNextPage' | 'fetchNextPage'>

/** A sentinel ref for the end of an infinite query's list: the next page loads as it comes near.
 *  `count` (the items so far) re-arms it after each page. */
export function useNextPage(q: Pages, count: number) {
  const sentinel = useRef<HTMLDivElement>(null)
  useLoadMore(sentinel, !!q.hasNextPage && !q.isFetchingNextPage, () => q.fetchNextPage(), [count])
  return sentinel
}
