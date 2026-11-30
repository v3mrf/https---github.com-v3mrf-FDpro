
from io import BytesIO

from PIL import Image, ImageOps

from django import forms
from django.core.files.base import ContentFile
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import ContactMessage, Service, UserProfile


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
