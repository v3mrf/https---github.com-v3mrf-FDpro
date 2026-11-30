from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .models import ContactMessage, Service, ServiceDetail, UserProfile


admin.site.register(Service)
admin.site.register(ServiceDetail)


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    extra = 0
    min_num = 1
    max_num = 1
    verbose_name_plural = 'Account type'


User = get_user_model()
admin.site.unregister(User)


@admin.register(User)
class AccountUserAdmin(UserAdmin):
    inlines = (UserProfileInline,)
    list_display = (*UserAdmin.list_display, 'account_type')
    list_filter = (*UserAdmin.list_filter, 'profile__role')

    def get_inlines(self, request, obj=None):
        # Newly created users get a profile from the post_save signal. Edit
        # that existing profile on the change page, avoiding duplicate rows.
        return self.inlines if obj is not None else ()

    @admin.display(description='Account type')
    def account_type(self, obj):
        return obj.profile.account_type_label


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'created_at')
    search_fields = ('name', 'email', 'message')
    ordering = ('-created_at',)
