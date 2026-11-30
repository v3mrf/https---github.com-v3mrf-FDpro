

from django.contrib import admin
from .models import Service, ServiceDetail

admin.site.register(Service)
admin.site.register(ServiceDetail)


from .models import ContactMessage

@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'created_at')
    search_fields = ('name', 'email', 'message')
    ordering = ('-created_at',)