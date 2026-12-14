"""Calendar kinds (docs/calendar/KINDS.md): own, subscribed, generated. Nothing is deleted or changed but the kind.

Every existing calendar stays own (its synced events become read-only except the fields a sync never writes),
unless it is clearly a pure copy of its source (an iCalendar link, a Google calendar, UWaterloo WCMS): one that syncs
automatically, and nothing in it is anyone's own: every event came from the source (has a sync id), none has been changed where a sync doesn't write
(category, colour, icon, tags, place, meeting link, visibility, priority/done, reminders, people), and none is
cancelled or gone from the source (a calendar that kept those holds history the source no longer has). Those
become subscribed: from then on they copy all of their source, and drop what leaves it.

The decision for every synced calendar is recorded in CalendarMigrationLog (step "0041_calendar_kinds").
"""

from django.db import migrations, models
from django.db.models import Q

CHANGED_HERE = (Q(sync_id__isnull=True) | Q(status="cancelled") | ~Q(event_category__legacy_id=0)
                | (~Q(colour__isnull=True) & ~Q(colour="")) | (~Q(icon__isnull=True) & ~Q(icon="")) | ~Q(tags=[])
                | Q(place__isnull=False) | ~Q(meeting_url="") | ~Q(visibility="default")
                | Q(custom_info__has_key="legacy_priority") | Q(custom_info__has_key="legacy_completed")
                | Q(reminders__isnull=False) | Q(attendees__isnull=False))


def why_own(cal, Event):
    """Why a synced calendar stays own, or "" when it's a pure copy of its source."""
    if not cal.calendar_url:
        return "no link"
    if not cal.auto_sync:
        return "doesn't sync automatically (an import)"
    if Event.objects.filter(calendar=cal).filter(CHANGED_HERE).exists():
        return "has events of its own, changed or dropped by the source"
    return ""


def classify(apps, schema_editor):
    Calendar = apps.get_model("scheduler", "Calendar")
    Event = apps.get_model("scheduler", "Event")
    details = []
    for cal in Calendar.objects.exclude(calendar_type=0).order_by("id"):
        why = why_own(cal, Event)
        if not why:
            Calendar.objects.filter(pk=cal.pk).update(kind="subscribed")
        details.append({"step": "calendar_kind", "calendar": cal.pk, "name": cal.name,
                        "kind": "own" if why else "subscribed", "why": why or "a pure copy of its source"})
    counts = {"subscribed": sum(d["kind"] == "subscribed" for d in details),
              "own": Calendar.objects.count() - sum(d["kind"] == "subscribed" for d in details)}
    apps.get_model("scheduler", "CalendarMigrationLog").objects.create(step="0041_calendar_kinds", counts=counts,
                                                                      details=details)
    print(f"\n  Calendar kinds: {counts}")


class Migration(migrations.Migration):

    dependencies = [
        ('scheduler', '0040_hex_colours'),
    ]

    operations = [
        migrations.AddField(
            model_name='calendar',
            name='kind',
            field=models.CharField(choices=[('own', 'Own'), ('subscribed', 'Subscribed'), ('generated', 'Generated')],
                                   default='own', max_length=10),
        ),
        migrations.AddField(
            model_name='calendar',
            name='generator',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.RunPython(classify, migrations.RunPython.noop),
    ]
