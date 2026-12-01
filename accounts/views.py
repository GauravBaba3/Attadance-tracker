from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from attendance.models import AttendanceSettings

from .forms import CustomPasswordChangeForm, LoginForm, ProfileUpdateForm, RegisterForm


def register_view(request):
    """Public registration view creating a standard non-staff user with fresh settings."""
    if request.user.is_authenticated:
        return redirect('entry')

    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            AttendanceSettings.get_for_user(user)
            login(request, user, backend='accounts.backends.EmailBackend')
            messages.success(request, f'Welcome, {user.full_name}! Your account has been created.')
            return redirect('entry')
    else:
        form = RegisterForm()

    return render(request, 'accounts/register.html', {
        'page_title': 'Create Account',
        'form': form,
    })


def login_view(request):
    """Email and password login view."""
    if request.user.is_authenticated:
        return redirect('entry')

    next_url = request.POST.get('next') or request.GET.get('next') or ''

    if request.method == 'POST':
        form = LoginForm(request=request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            return redirect('entry')
    else:
        form = LoginForm(request=request)

    return render(request, 'accounts/login.html', {
        'page_title': 'Sign In',
        'form': form,
        'next_url': next_url,
    })


@require_POST
def logout_view(request):
    """POST-only CSRF-protected logout endpoint."""
    logout(request)
    messages.info(request, 'You have been signed out.')
    return redirect('login')


@login_required
def profile_view(request):
    """Profile and password management for the logged-in user only."""
    profile_form = ProfileUpdateForm(instance=request.user)
    password_form = CustomPasswordChangeForm(user=request.user)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'update_profile':
            profile_form = ProfileUpdateForm(request.POST, instance=request.user)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, 'Profile details updated successfully.')
                return redirect('profile')
        elif action == 'change_password':
            password_form = CustomPasswordChangeForm(user=request.user, data=request.POST)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, 'Your password has been updated securely.')
                return redirect('profile')

    return render(request, 'accounts/profile.html', {
        'page_title': 'Profile & Account Settings',
        'profile_form': profile_form,
        'password_form': password_form,
    })
