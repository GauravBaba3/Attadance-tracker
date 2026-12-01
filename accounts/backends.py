from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailBackend(ModelBackend):
    """Authenticate users by case-insensitive email and password."""

    def authenticate(self, request, username=None, password=None, email=None, **kwargs):
        login_email = (email or username or '').strip().lower()
        if not login_email or password is None:
            return None

        UserModel = get_user_model()
        try:
            user = UserModel.objects.get(email__iexact=login_email)
        except UserModel.DoesNotExist:
            # Run default password hasher to mitigate timing side-channels.
            UserModel().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
