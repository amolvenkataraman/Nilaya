from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm, UsernameField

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
    
    fieldsets = UserAdmin.fieldsets + (
        ("Other", {
            'fields': ('birthday', 'timezone', 'profile_picture', 'description', 'friends', 'user_groups', 'newuser',),
        }),
    )


admin.site.register(ComptechUser, CTUAdmin)
admin.site.register(UserGroup)
admin.site.register(FriendRequest)