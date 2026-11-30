
from django.db import models
from django.conf import settings


class Service(models.Model):

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True
    )

    name = models.CharField(max_length=100)
    description = models.TextField()

    def __str__(self):
        return self.name


class ServiceDetail(models.Model):

    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE
    )

    title = models.CharField(max_length=100)
    description = models.TextField()

    def __str__(self):
        return self.title
class ContactMessage(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField()
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

class UserProfile(models.Model):
    class Role(models.TextChoices):
        CUSTOMER = 'customer', 'Customer'
        NANNY = 'nanny', 'Nanny'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER)

    @property
    def account_type_label(self):
        # Administrative access always follows Django's actual permissions.
        if self.user.is_staff or self.user.is_superuser:
            return 'Admin'
        return self.get_role_display()

    def __str__(self):
        return f'{self.user.get_username()} ({self.account_type_label})'
