// What any signed-in page can ask of the shell: open the command palette or one of the apps' create entries
// ("New task": shell/Shell.tsx keeps which is open), sign out, set the tab's title. Its own module so the chrome
// (AppPage) uses it without loading the shell's root.
import { createContext, useContext, useEffect } from 'react'
import { toast } from '../components/toast'
import { post } from '../lib/api'
import { signedOut } from '../lib/owner'

/** Sign out, then go to the sign-in page. If it fails (offline, server down, CSRF) stay here and say so:
 *  showing the sign-in page while the session is still signed in would mislead on a shared computer. */
export async function logout() {
  try {
    await post('auth/logout')
  } catch {
    return void toast.error("Couldn't log out. Check your connection and try again; you're still signed in.")
  }
  signedOut()
  window.location.assign('/login')
}

export function usePageTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · Nilaya` : 'Nilaya'
  }, [title])
}

export interface Globals {
  openPalette: () => void
  /** Open a create entry's dialog, by the entry's id ('task'). */
  openCreate: (id: string) => void
}
export const GlobalsContext = createContext<Globals>({ openPalette: () => {}, openCreate: () => {} })
export const useGlobals = () => useContext(GlobalsContext)
