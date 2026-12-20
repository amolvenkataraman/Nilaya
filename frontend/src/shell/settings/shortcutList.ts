// Every keyboard shortcut in the web app, for Settings › Keyboard shortcuts: the shell's own (Everywhere: the palette,
// the apps' create keys and g-jumps, shell/Shell.tsx), then each app's in menu order, from its definition (apps
// that are off are left out). Keys are written as in the Tasks help ("g t", "j / k", "Ctrl K"): spaces separate key
// caps, a lone "/" or "–" between them is text. Each app's list mirrors the handlers it names; update it when they
// change (Tasks' comes from its own help table, so it can't drift).
import type { ShortcutGroup } from '../../sdk/app'
import { menu } from '../nav'
import { CREATE, SHORTCUTS as APP_SHORTCUTS } from '../registry'

export const SHORTCUTS: ShortcutGroup[] = [
  [
    'Everywhere',
    [
      ['Ctrl K', 'Search or jump to'],
      ['/', 'Search'],
      ...CREATE.filter((c) => c.key).map((c): [string, string] => [c.key!, c.label]),
      ...menu()
        .apps.filter((a) => a.key)
        .map((a): [string, string] => [`g ${a.key}`, `Go to ${a.label}`]),
    ],
  ],
  ...APP_SHORTCUTS,
]
