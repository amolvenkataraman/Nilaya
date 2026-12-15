// Home's cards, loaded with Home's own code before it renders: a card under Suspense made React 19 hold the fallback
// for ~300 ms. A card's data is still fetched only when it mounts (near the viewport, for a `lazy` one).
import type { ComponentType } from 'react'
import { HOME_CARDS } from '../registry'

export interface LoadedCard {
  Card: ComponentType
  useSummary?: (now: Date) => string[]
}

/** The cards that are on, by id, once loadHome has run. */
export const CARDS = new Map<string, LoadedCard>()
/** The cards' summary hooks, in card order: always the same ones (the cards are fixed for the page's life). */
export const SUMMARIES: ((now: Date) => string[])[] = []

export async function loadHome() {
  const [page, ...mods] = await Promise.all([import('./Dashboard'), ...HOME_CARDS.map((c) => c.card())])
  if (!CARDS.size)
    for (const [i, c] of HOME_CARDS.entries()) {
      const { default: Card, useSummary } = mods[i]
      CARDS.set(c.id, { Card, useSummary })
      if (useSummary) SUMMARIES.push(useSummary)
    }
  return page
}
