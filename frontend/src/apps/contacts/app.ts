// Contacts: what the app hands the shell (sdk/app.ts). Its menu entry comes from server/apps/contacts/app.toml.
import { defineApp } from '@nilaya/sdk'

export default defineApp({
  id: 'contacts',
  routes: [{ path: '/contacts', page: () => import('./ContactsPage') }],
  links: [{ label: 'Contacts', sub: 'People', to: '/contacts' }],
  shortcuts: [
    [
      'Contacts',
      [
        ['/', 'Search contacts'],
        ['n', 'New contact'],
        ['j / k', 'Next / previous contact (or ↓ ↑)'],
        ['e', 'Edit the open contact'],
        ['Esc', 'Clear the search'],
      ],
    ],
  ],
  reminders: {
    section: 'app',
    settings: 'contacts/settings',
    rows: [
      {
        kind: 'select',
        id: 'rm-bday',
        field: 'birthday_reminders',
        label: 'Birthdays',
        hint: "Reminders for your contacts' birthdays",
        options: [
          ['off', 'Off'],
          ['day_before', 'The day before'],
          ['on_day', 'On the day'],
        ],
        when: 'contacts.reminders',
      },
      {
        kind: 'switch',
        field: 'keep_in_touch_reminders',
        label: 'Keep in touch',
        hint: "When it's time to reach out to someone",
        toggleLabel: 'Keep in touch reminders',
        when: 'contacts.reminders',
      },
    ],
  },
  exports: () => import('./people'),
})
