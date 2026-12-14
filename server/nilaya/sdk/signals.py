# SPDX-License-Identifier: MIT
"""Signals apps send each other instead of foreign keys across apps.

An app that points at another app's rows (`place_ref`, `contact_ref`) connects to that app's signal and clears or
moves its refs; the sending app never needs to know who listens. All are sent after the change is saved, inside
its transaction, with `owner` (the users.User whose data it is) and the ids.

    place_deleted(owner, ids)            a place or places went (Places)
    contact_deleted(owner, ids)          contacts went (Contacts)
    contacts_merged(owner, ids, into)    contacts `ids` were merged into `into` (Contacts)
"""

from django.dispatch import Signal

place_deleted = Signal()
contact_deleted = Signal()
contacts_merged = Signal()
