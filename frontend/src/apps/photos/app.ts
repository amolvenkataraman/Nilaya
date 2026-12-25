// Photos: what the app hands the shell (sdk/app.ts). Its menu entry comes from server/apps/photos/app.toml.
import { defineApp } from '@nilaya/sdk'
import { photoAlbumsQuery, photoHiddenModeQuery, photoLibrariesQuery, photoSummaryQuery, photoTrashQuery } from './photoQueries'

export default defineApp({
  id: 'photos',
  routes: [
    {
      path: '/photos/*',
      page: () => import('./PhotosPage'),
      // Same tick: one GET /photos/sidebar serves all five.
      prefetch: (qc) => {
        for (const q of [photoSummaryQuery(), photoAlbumsQuery(), photoLibrariesQuery(), photoHiddenModeQuery(), photoTrashQuery()])
          qc.prefetchQuery(q)
      },
    },
    { path: '/shared/albums/:id', page: () => import('./SharedAlbum'), access: 'public' },
  ],
  palette: {
    actions: [
      { id: 'a-albums', label: 'Photo albums', icon: 'album', to: '/photos/albums' },
      { id: 'a-favourites', label: 'Favourite photos', icon: 'heart', to: '/photos?favourites=1' },
      { id: 'a-gg', group: 'Photos', label: 'Geoguessr', icon: 'globe', to: '/photos/geoguessr' },
      { id: 'a-locate', group: 'Photos', label: 'Add missing photo locations', icon: 'pin', to: '/photos/locate' },
      { id: 'a-trash', group: 'Photos', label: 'Trash', icon: 'trash', to: '/photos/trash' },
    ],
  },
  links: [{ label: 'Albums', sub: 'Photos', to: '/photos/albums' }],
  shortcuts: [
    [
      'Photos',
      [
        ['Shift H', 'Show / hide hidden photos'],
        ['← / →', 'Previous / next photo'],
        ['+ / −', 'Zoom in / out'],
        ['0', 'Reset zoom'],
        ['i', 'Photo info'],
        ['f', 'Add the photo to your favourites, or take it out'],
        ['Esc', 'Close the photo, or leave selecting'],
        ['Del', 'Delete the selected photos'],
        ['Enter', 'Geoguessr: guess, then next round'],
        ['n', 'Geoguessr: next round'],
        ['Enter', 'Locate: save the location'],
        ['s', 'Locate: skip the photo'],
      ],
    ],
  ],
  exports: () => import('./exports'),
})
