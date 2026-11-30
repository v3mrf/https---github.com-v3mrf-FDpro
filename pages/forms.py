
from io import BytesIO

from PIL import Image, ImageOps

from django import forms
from django.core.files.base import ContentFile
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import ContactMessage, Service, UserProfile, NannyListing, Booking, Review


class ServiceForm(forms.ModelForm):

    class Meta:
        model = Service
        fields = ['name', 'description']


class RegisterForm(UserCreationForm):

    role = forms.ChoiceField(
        label='Account type',
        choices=UserProfile.Role.choices,
        initial=UserProfile.Role.CUSTOMER,
        widget=forms.Select(attrs={'aria-describedby': 'account-type-help'}),
    )

    def _save_m2m(self):
        # UserCreationForm calls this after saving the user, including when
        # callers use save(commit=False), user.save(), and save_m2m().
        super()._save_m2m()
        UserProfile.objects.update_or_create(
            user=self.instance,
            defaults={'role': self.cleaned_data['role']},
        )

    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = [
            'username',
            'email',
            'first_name',
            'last_name',
            'password1',
            'password2'
        ]

class ContactForm(forms.ModelForm):
    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'message']


class ProfilePhotoForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ['avatar']
        labels = {'avatar': 'Profile photo'}
        help_texts = {'avatar': 'JPG, PNG or WebP, up to 5 MB. You can replace or remove your photo anytime.'}
        widgets = {
            'avatar': forms.ClearableFileInput(attrs={'accept': 'image/jpeg,image/png,image/webp'}),
        }

    def clean_avatar(self):
        upload = self.cleaned_data.get('avatar')
        if not upload or not self.files.get('avatar'):
            return upload
        if upload.size > 5 * 1024 * 1024:
            raise forms.ValidationError('Please choose an image smaller than 5 MB.')
        try:
            upload.seek(0)
            with Image.open(upload) as image:
                if image.format not in ('JPEG', 'PNG', 'WEBP'):
                    raise forms.ValidationError('Please choose a JPG, PNG or WebP image.')
                if image.width > 4096 or image.height > 4096:
                    raise forms.ValidationError('Image dimensions must not exceed 4096 pixels.')
                image = ImageOps.exif_transpose(image)
                image.thumbnail((512, 512))
                rgba = image.convert('RGBA')
                result = Image.new('RGB', rgba.size, 'white')
                result.paste(rgba, mask=rgba.getchannel('A'))
                output = BytesIO()
                result.save(output, format='JPEG', quality=90)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise forms.ValidationError('This image could not be processed. Please choose another photo.') from error
        return ContentFile(output.getvalue(), name='avatar.jpg')


class NannyListingForm(forms.ModelForm):
    class Meta:
        model = NannyListing
        fields = ['name', 'bio', 'city', 'experience_years', 'specialties', 'languages', 'hourly_rate', 'available']
        labels = {'name': 'Display name', 'bio': 'Biography / CV', 'hourly_rate': 'Hourly rate (KD)', 'available': 'Available for new bookings'}
        widgets = {'bio': forms.Textarea(attrs={'rows': 6})}


class BookingForm(forms.ModelForm):
    class Meta:
        model = Booking
        fields = ['date', 'time', 'hours', 'message']
        widgets = {'date': forms.DateInput(attrs={'type': 'date'}), 'time': forms.TimeInput(attrs={'type': 'time'}), 'message': forms.Textarea(attrs={'rows': 3})}

    def clean_date(self):
        from django.utils import timezone
        value = self.cleaned_data['date']
        if value < timezone.localdate():
            raise forms.ValidationError('Please choose today or a future date.')
        return value


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ['rating', 'text']
        widgets = {'rating': forms.Select(choices=[(i, str(i) + ' / 5') for i in range(1, 6)]), 'text': forms.Textarea(attrs={'rows': 4})}


class AccountManagementForm(forms.Form):
    role = forms.ChoiceField(choices=UserProfile.Role.choices)
    is_active = forms.BooleanField(required=False)


class NannySearchForm(forms.Form):
    q = forms.CharField(required=False, max_length=100, label='Name, city or skill')
    max_rate = forms.DecimalField(required=False, min_value=0, max_digits=6, decimal_places=2, label='Maximum KD / hour')
    available = forms.BooleanField(required=False, label='Available only')
    sort = forms.ChoiceField(required=False, choices=[('', 'Name'), ('rate', 'Lowest hourly rate'), ('experience', 'Most experience'), ('rating', 'Highest rating')])
