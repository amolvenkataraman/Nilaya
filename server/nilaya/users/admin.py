from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm, UsernameField

from . import two_factor
from .models import *


class LowercaseUsernameField(UsernameField):
    """Folds capitals before the field's rule is checked, as sign-in and Settings do (User.normalize_username)."""

    def to_python(self, value):
        value = super().to_python(value)
        return value.strip().lower() if isinstance(value, str) else value


class AccountCreationForm(AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        model = User
        field_classes = {"username": LowercaseUsernameField}


class AccountChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        field_classes = {"username": LowercaseUsernameField}


# Register your models here.
class AccountAdmin(UserAdmin):
    add_form = AccountCreationForm
    form = AccountChangeForm
    search_fields = ('id', 'username', 'first_name', 'last_name', 'email')
    list_display = UserAdmin.list_display + ('two_step',)
    list_select_related = ('two_factor',)
    actions = ['reset_two_factor']

    fieldsets = UserAdmin.fieldsets + (
        ("Other", {
            'fields': ('kind', 'home', 'birthday', 'time_zone', 'profile_picture', 'description', 'user_groups'),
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


admin.site.register(User, AccountAdmin)
admin.site.register(UserGroup)
