// SPDX-License-Identifier: MIT
// Settings › Bookmarks: whether links open in a new tab. Kept in this browser (useNewTab), so each device has its own.
import { cardClass, SettingRow, SettingsSection, Switch } from '@nilaya/sdk/ui'
import { useNewTab } from './api'

export default function Settings() {
  const [newTab, setNewTab] = useNewTab()
  return (
    <SettingsSection id="set-bookmarks" title="Bookmarks" description="Saved in this browser only, so each device can differ.">
      <div className={cardClass}>
        <SettingRow label="Open links in a new tab" hint="On the Bookmarks page, Home's card and in search" inline>
          <Switch checked={newTab} onChange={setNewTab} ariaLabel="Open links in a new tab" />
        </SettingRow>
      </div>
    </SettingsSection>
  )
}
