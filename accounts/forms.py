from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.password_validation import validate_password

User = get_user_model()


class RegisterForm(forms.Form):
    """Public user registration form using Full Name, Email, and Password."""

    full_name = forms.CharField(
        max_length=150,
        label='Full Name',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your full name',
            'autocomplete': 'name',
            'id': 'id_full_name',
        }),
    )
    email = forms.EmailField(
        label='Email Address',
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'you@example.com',
            'autocomplete': 'email',
            'id': 'id_email',
        }),
    )
    password1 = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Create a strong password',
            'autocomplete': 'new-password',
            'id': 'id_password1',
        }),
    )
    password2 = forms.CharField(
        label='Confirm Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Re-enter your password',
            'autocomplete': 'new-password',
            'id': 'id_password2',
        }),
    )

    def clean_full_name(self):
        value = (self.cleaned_data.get('full_name') or '').strip()
        if not value:
            raise forms.ValidationError('Please enter your full name.')
        return value

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email address already exists.')
        return email

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')

        if password1:
            temp_user = User(
                email=cleaned_data.get('email', ''),
                full_name=cleaned_data.get('full_name', ''),
            )
            try:
                validate_password(password1, user=temp_user)
            except forms.ValidationError as exc:
                self.add_error('password1', exc)

        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'Passwords do not match.')

        return cleaned_data

    def save(self):
        return User.objects.create_user(
            email=self.cleaned_data['email'],
            full_name=self.cleaned_data['full_name'],
            password=self.cleaned_data['password1'],
        )


class LoginForm(forms.Form):
    """Email and password login form."""

    email = forms.EmailField(
        label='Email Address',
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'you@example.com',
            'autocomplete': 'email',
            'id': 'id_login_email',
        }),
    )
    password = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your password',
            'autocomplete': 'current-password',
            'id': 'id_login_password',
        }),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        email = (cleaned_data.get('email') or '').strip().lower()
        password = cleaned_data.get('password')

        if email and password:
            self.user_cache = authenticate(self.request, email=email, password=password)
            if self.user_cache is None:
                raise forms.ValidationError('Invalid email address or password.')
        return cleaned_data

    def get_user(self):
        return self.user_cache


class ProfileUpdateForm(forms.ModelForm):
    """Form allowing the logged-in user to update their Full Name and Email Address."""

    class Meta:
        model = User
        fields = ['full_name', 'email']
        labels = {
            'full_name': 'Full Name',
            'email': 'Email Address',
        }
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control', 'id': 'id_profile_full_name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'id': 'id_profile_email'}),
        }

    def clean_full_name(self):
        value = (self.cleaned_data.get('full_name') or '').strip()
        if not value:
            raise forms.ValidationError('Full name cannot be empty.')
        return value

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('This email address is already associated with another account.')
        return email


class CustomPasswordChangeForm(PasswordChangeForm):
    """Password change form styled to match existing UI."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['old_password'].label = 'Current Password'
        self.fields['new_password1'].label = 'New Password'
        self.fields['new_password2'].label = 'Confirm New Password'
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
