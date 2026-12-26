import datetime

from celery import shared_task
from django.contrib.sessions.models import Session
from django.db.models import Q
from django.utils import timezone

from .models import Notification, SentReminder
from .service import deliver


@shared_task
def deliver_notification(notification_id):
    notification = Notification.objects.select_related("user").filter(id=notification_id).first()
    if notification is not None:
        deliver(notification)


@shared_task
def deliver_held_notifications():
    """Push what quiet hours held back once they're over, unless it was read (or deleted) in the app meanwhile, or
    has expired (a reminder for an event that's already over isn't pushed at 7 am). Beat runs this every minute;
    the single-row claim keeps an overlapping run from sending anything twice."""
    now = timezone.now()
    fresh = Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    Notification.objects.filter(deliver_after__lte=now).filter(Q(read=True) | ~fresh).update(deliver_after=None)
    sent = 0
    for n in Notification.objects.select_related("user").filter(fresh, deliver_after__lte=now, read=False):
        if Notification.objects.filter(fresh, id=n.id, deliver_after__isnull=False, read=False).update(deliver_after=None):
            deliver(n)
            sent += 1
    return sent


@shared_task
def cleanup_expired_notifications():
    """Delete notifications past their expiry, reminder dedupe keys older than 30 days (every reminder they
    stopped is long past), and sign-ins past theirs (Django never deletes those itself)."""
    now = timezone.now()
    deleted, _ = Notification.objects.filter(expires_at__lt=now).delete()
    SentReminder.objects.filter(sent_at__lt=now - datetime.timedelta(days=30)).delete()
    Session.objects.filter(expire_date__lt=now).delete()
    return deleted
