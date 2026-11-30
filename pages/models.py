
from uuid import uuid4

from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.templatetags.static import static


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

def profile_photo_path(instance, filename):
    extension = filename.rsplit('.', 1)[-1].lower()
    if extension not in ('jpg', 'jpeg', 'png', 'webp'):
        extension = 'jpg'
    return f'avatars/{uuid4().hex}.{extension}'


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
    avatar = models.ImageField(upload_to=profile_photo_path, blank=True)

    @property
    def account_type_label(self):
        # Administrative access always follows Django's actual permissions.
        if self.user.is_staff or self.user.is_superuser:
            return 'Admin'
        return self.get_role_display()

    def __str__(self):
        return f'{self.user.get_username()} ({self.account_type_label})'


class NannyListing(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='nanny_listing')
    name = models.CharField(max_length=100)
    bio = models.TextField(max_length=3000)
    city = models.CharField(max_length=80)
    experience_years = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(60)])
    specialties = models.CharField(max_length=250)
    languages = models.CharField(max_length=150, default='Arabic')
    hourly_rate = models.DecimalField(max_digits=6, decimal_places=2, validators=[MinValueValidator(0)])
    available = models.BooleanField(default=True)
    is_published = models.BooleanField(default=False)
    is_demo = models.BooleanField(default=False)
    demo_photo = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['name']

    @property
    def photo_url(self):
        if self.is_demo and self.demo_photo:
            return static(self.demo_photo)
        if self.user_id and self.user.profile.avatar:
            return self.user.profile.avatar.url
        return ''

    def __str__(self):
        return self.name


class Favorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='favorites')
    nanny = models.ForeignKey(NannyListing, on_delete=models.CASCADE, related_name='favorites')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'nanny'], name='unique_favorite_nanny')]


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        DECLINED = 'declined', 'Declined'
        CANCELLED = 'cancelled', 'Cancelled'
        COMPLETED = 'completed', 'Completed'

    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='bookings')
    nanny = models.ForeignKey(NannyListing, on_delete=models.PROTECT, related_name='bookings')
    date = models.DateField()
    time = models.TimeField()
    hours = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    message = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.customer} / {self.nanny} / {self.date}'


class Review(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='reviews')
    nanny = models.ForeignKey(NannyListing, on_delete=models.CASCADE, related_name='reviews')
    author_name = models.CharField(max_length=100)
    demo_photo = models.CharField(max_length=200, blank=True)
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    text = models.TextField(max_length=1000)
    is_demo = models.BooleanField(default=False)
    is_approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['user', 'nanny'], name='unique_customer_nanny_review')]

    @property
    def photo_url(self):
        if self.is_demo and self.demo_photo:
            return static(self.demo_photo)
        if self.user_id and self.user.profile.avatar:
            return self.user.profile.avatar.url
        return ''

    @property
    def stars(self):
        return '★' * self.rating + '☆' * (5 - self.rating)

    def __str__(self):
        return f'{self.author_name}: {self.rating}/5'
