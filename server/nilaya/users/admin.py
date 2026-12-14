from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm, UsernameField

from . import two_factor
from .models import *


class LowercaseUsernameField(UsernameField):
    """Folds capitals before the field's rule is checked, as sign-in and Settings do (ComptechUser.normalize_username)."""

    def to_python(self, value):
        value = super().to_python(value)
        return value.strip().lower() if isinstance(value, str) else value


class CTUCreationForm(AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        model = ComptechUser
        field_classes = {"username": LowercaseUsernameField}


class CTUChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = ComptechUser
        field_classes = {"username": LowercaseUsernameField}


# Register your models here.
class CTUAdmin(UserAdmin):
    add_form = CTUCreationForm
    form = CTUChangeForm
    search_fields = ('id', 'username', 'first_name', 'last_name', 'email')
    list_display = UserAdmin.list_display + ('two_step',)
    list_select_related = ('two_factor',)
    actions = ['reset_two_factor']

    fieldsets = UserAdmin.fieldsets + (
        ("Other", {
            'fields': ('birthday', 'timezone', 'profile_picture', 'description', 'friends', 'user_groups', 'newuser',),
        }),
    )

    @admin.display(boolean=True, description="Two-step sign-in")
    def two_step(self, obj):
        return two_factor.of(obj) is not None

    @admin.action(description="Reset two-step sign-in (lost phone and recovery codes)", permissions=["change"])
    def reset_two_factor(self, request, queryset):
        by = request.user.get_full_name() or request.user.username
        done = [user for user in queryset if two_factor.turn_off(user, by=by)]
        for user in done:
            self.log_change(request, user, "Reset two-step sign-in")
        names = ", ".join(user.username for user in done) or "nobody (it was off)"
        self.message_user(request, f"Two-step sign-in turned off for {names}. They were notified and can turn it on "
                                   "again in Settings.")


admin.site.register(ComptechUser, CTUAdmin)
admin.site.register(UserGroup)
admin.site.register(FriendRequest)