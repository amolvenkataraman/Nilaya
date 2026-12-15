from django.contrib import admin

from .models import Bucket, Comment, Label, Member, Project, Reminder, SavedView, Settings, Task


class BucketInline(admin.TabularInline):
    model = Bucket
    extra = 0


class MemberInline(admin.TabularInline):
    model = Member
    extra = 0


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "is_inbox", "archived", "created_at")
    list_filter = ("is_inbox", "archived")
    search_fields = ("name", "owner__username")
    inlines = [BucketInline, MemberInline]


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "project", "due_at", "done")
    list_filter = ("done",)
    search_fields = ("title", "owner__username")
    raw_id_fields = ("parent", "owner", "project", "bucket")


admin.site.register([Label, Reminder, Comment, SavedView, Settings])
