// Which app the route showing belongs to: the routes (shell/routes.tsx) provide it, AppPage reads it for its logo,
// title and remembered sidebar state. Its own tiny module so the router can provide it without loading the chrome.
import { createContext } from 'react'

export const AppIdContext = createContext('home')
