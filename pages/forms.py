
from django import forms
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