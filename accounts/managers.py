from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    """Custom manager for email-based User authentication."""

    use_in_migrations = True

    def _create_user(self, email, full_name='', password=None, **extra_fields):
        if not email:
            raise ValueError('An email address is required.')
        normalized_email = self.normalize_email(email).strip().lower()
        user = self.model(
            email=normalized_email,
            full_name=(full_name or '').strip(),
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, full_name='', password=None, **extra_fields):
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        return self._create_user(email, full_name=full_name, password=password, **extra_fields)

    def create_superuser(self, email, full_name='Administrator', password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')
        return self._create_user(email, full_name=full_name, password=password, **extra_fields)
