from django.contrib import admin

from .models import ApiKey


@admin.register(ApiKey)
class ApiKeyAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "prefix", "created_at", "last_used_at", "expires_at")
    search_fields = ("name", "user__username", "prefix")
    readonly_fields = ("prefix", "hashed", "created_at", "last_used_at", "last_used_ip")
