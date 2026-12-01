from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from attendance.models import AttendanceRecord, AttendanceSettings, SaturdaySchedule

User = get_user_model()


class AuthenticationAndProfileTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_registration_creates_normal_user_with_fresh_dashboard(self):
        res = self.client.post(reverse('register'), {
            'full_name': 'Alice Example',
            'email': 'Alice@Example.com',
            'password1': 'StrongPass!234',
            'password2': 'StrongPass!234',
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        user = User.objects.get(email='alice@example.com')
        self.assertEqual(user.full_name, 'Alice Example')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(AttendanceSettings.objects.filter(user=user).exists())
        self.assertEqual(AttendanceRecord.objects.filter(user=user).count(), 0)
        self.assertEqual(SaturdaySchedule.objects.filter(user=user).count(), 0)

    def test_registration_rejects_invalid_and_duplicate_emails_and_password_errors(self):
        User.objects.create_user(email='dup@example.com', full_name='Existing', password='StrongPass!234')

        # Case-insensitive duplicate email
        res_dup = self.client.post(reverse('register'), {
            'full_name': 'New User',
            'email': 'DUP@Example.com',
            'password1': 'StrongPass!234',
            'password2': 'StrongPass!234',
        })
        self.assertEqual(res_dup.status_code, 200)
        self.assertEqual(User.objects.filter(email__iexact='dup@example.com').count(), 1)

        # Invalid email
        res_bad_email = self.client.post(reverse('register'), {
            'full_name': 'New User',
            'email': 'not-an-email',
            'password1': 'StrongPass!234',
            'password2': 'StrongPass!234',
        })
        self.assertFormError(res_bad_email.context['form'], 'email', 'Enter a valid email address.')

        # Password mismatch
        res_mismatch = self.client.post(reverse('register'), {
            'full_name': 'New User',
            'email': 'fresh@example.com',
            'password1': 'StrongPass!234',
            'password2': 'DifferentPass!234',
        })
        self.assertIn('password2', res_mismatch.context['form'].errors)

        # Weak password rejected by Django validators
        res_weak = self.client.post(reverse('register'), {
            'full_name': 'New User',
            'email': 'fresh2@example.com',
            'password1': '12345',
            'password2': '12345',
        })
        self.assertIn('password1', res_weak.context['form'].errors)

    def test_email_login_logout_and_unauthenticated_redirects(self):
        User.objects.create_user(email='bob@example.com', full_name='Bob', password='StrongPass!234')

        # Private routes require authentication
        for url_name in ('entry', 'analytics', 'settings', 'profile'):
            res = self.client.get(reverse(url_name))
            self.assertEqual(res.status_code, 302)
            self.assertIn(reverse('login'), res.url)

        # Invalid login
        res_bad = self.client.post(reverse('login'), {
            'email': 'bob@example.com',
            'password': 'WrongPassword!',
        })
        self.assertEqual(res_bad.status_code, 200)
        self.assertFalse(res_bad.wsgi_request.user.is_authenticated)

        # Case-insensitive email login succeeds
        res_ok = self.client.post(reverse('login'), {
            'email': 'BOB@Example.com',
            'password': 'StrongPass!234',
        }, follow=True)
        self.assertEqual(res_ok.status_code, 200)
        self.assertTrue(res_ok.wsgi_request.user.is_authenticated)

        # Normal user cannot access Django Admin
        res_admin = self.client.get('/admin/')
        self.assertEqual(res_admin.status_code, 302)
        self.assertIn('/admin/login/', res_admin.url)

        # GET logout rejected; POST logout logs out
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        res_out = self.client.post(reverse('logout'), follow=True)
        self.assertFalse(res_out.wsgi_request.user.is_authenticated)

    def test_profile_update_and_password_change_preserves_session(self):
        user = User.objects.create_user(email='carol@example.com', full_name='Carol Old', password='StrongPass!234')
        User.objects.create_user(email='taken@example.com', full_name='Taken', password='StrongPass!234')
        self.client.force_login(user)

        # Duplicate email rejected
        res_dup = self.client.post(reverse('profile'), {
            'action': 'update_profile',
            'full_name': 'Carol New',
            'email': 'TAKEN@example.com',
        })
        self.assertIn('email', res_dup.context['profile_form'].errors)

        # Valid profile update
        res_prof = self.client.post(reverse('profile'), {
            'action': 'update_profile',
            'full_name': 'Carol Updated',
            'email': 'Carol.New@example.com',
        }, follow=True)
        self.assertContains(res_prof, 'Profile details updated successfully.')
        user.refresh_from_db()
        self.assertEqual(user.full_name, 'Carol Updated')
        self.assertEqual(user.email, 'carol.new@example.com')

        # Wrong current password rejected
        res_bad_pw = self.client.post(reverse('profile'), {
            'action': 'change_password',
            'old_password': 'WrongPassword!',
            'new_password1': 'NewStrongPass!567',
            'new_password2': 'NewStrongPass!567',
        })
        self.assertIn('old_password', res_bad_pw.context['password_form'].errors)

        # Valid password change preserves session
        res_pw = self.client.post(reverse('profile'), {
            'action': 'change_password',
            'old_password': 'StrongPass!234',
            'new_password1': 'NewStrongPass!567',
            'new_password2': 'NewStrongPass!567',
        }, follow=True)
        self.assertContains(res_pw, 'Your password has been updated securely.')
        self.assertTrue(res_pw.wsgi_request.user.is_authenticated)

        # New email + new password work on fresh login; old password fails
        self.client.post(reverse('logout'))
        self.assertIsNone(self.client.session.get('_auth_user_id'))
        res_old_pw = self.client.post(reverse('login'), {
            'email': 'carol.new@example.com',
            'password': 'StrongPass!234',
        })
        self.assertFalse(res_old_pw.wsgi_request.user.is_authenticated)

        res_new_login = self.client.post(reverse('login'), {
            'email': 'carol.new@example.com',
            'password': 'NewStrongPass!567',
        }, follow=True)
        self.assertTrue(res_new_login.wsgi_request.user.is_authenticated)
