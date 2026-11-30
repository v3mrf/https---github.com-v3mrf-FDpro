from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .models import ContactMessage, Service, ServiceDetail, UserProfile, NannyListing, Favorite, Booking, Review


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


@admin.register(NannyListing)
class NannyListingAdmin(admin.ModelAdmin):
    list_display = ('name', 'user', 'city', 'hourly_rate', 'available', 'is_published', 'is_demo')
    list_filter = ('is_published', 'is_demo', 'available', 'city')
    search_fields = ('name', 'bio', 'user__username')


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ('customer', 'nanny', 'date', 'time', 'hours', 'status')
    list_filter = ('status', 'date')
    search_fields = ('customer__username', 'nanny__name')


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ('author_name', 'nanny', 'rating', 'is_demo', 'is_approved')
    list_filter = ('is_demo', 'is_approved', 'rating')
    search_fields = ('author_name', 'text', 'nanny__name')


admin.site.register(Favorite)
