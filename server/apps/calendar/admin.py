from django.contrib import admin

from .models import Attendee, Calendar, Category, Event, EventReminder, Invite, Member, Settings


class EventAdmin(admin.ModelAdmin):
    ordering = ('-start_at',)
    list_display = ('name', 'calendar', 'kind', 'start_at', 'status', 'category')
    list_filter = ('kind', 'status')
    raw_id_fields = ('recurrence_parent', 'created_by', 'category')


admin.site.register(Calendar)
admin.site.register(Member)
admin.site.register(Event, EventAdmin)
admin.site.register(Invite)
admin.site.register(Category)
admin.site.register(EventReminder)
admin.site.register(Attendee)
admin.site.register(Settings)
