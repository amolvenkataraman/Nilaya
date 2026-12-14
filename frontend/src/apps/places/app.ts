// Places: what the app hands the shell (sdk/app.ts). Its menu entry comes from server/apps/places/app.toml.
import { defineApp } from '@nilaya/sdk'

export default defineApp({
  id: 'places',
  routes: [{ path: '/places', page: () => import('./PlacesPage') }],
  links: [{ label: 'Places', sub: 'Map', to: '/places' }],
  shortcuts: [['Places', [['Esc', 'Stop adding a place']]]],
})
