from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class AttendanceSettings(models.Model):
    """
    Per-user settings for weekly off days and default logout behavior.
    weekly_off_days stores comma-separated weekday integers (0=Monday, 6=Sunday).
    Default is Saturday and Sunday: '5,6'.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='attendance_settings',
    )
    weekly_off_days = models.CharField(
        max_length=50,
        default='5,6',
        help_text="Comma-separated weekday integers (0=Mon, 6=Sun)",
    )
    default_login_enabled = models.BooleanField(
        default=False,
        help_text="Whether to prompt to apply a configured default login time when check-in is missing",
    )
    default_login_time = models.TimeField(
        null=True,
        blank=True,
        help_text="Configured default login time",
    )
    default_logout_enabled = models.BooleanField(
        default=False,
        help_text="Whether to prompt to apply a configured default logout time when check-out is missing",
    )
    default_logout_time = models.TimeField(
        null=True,
        blank=True,
        help_text="Configured default logout time (08:30 AM - 07:30 PM)",
    )
    daily_working_minutes = models.PositiveSmallIntegerField(default=555)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Attendance Settings"
        verbose_name_plural = "Attendance Settings"

    def __str__(self):
        return f"Settings ({self.user}, Off days: {self.weekly_off_days})"

    @property
    def daily_working_hours_part(self):
        return int(self.daily_working_minutes) // 60

    @property
    def daily_working_minutes_part(self):
        return int(self.daily_working_minutes) % 60

    def _validate_daily_working_minutes(self):
        if self.daily_working_minutes is None or isinstance(self.daily_working_minutes, bool):
            raise ValidationError({
                'daily_working_minutes': 'Daily working duration must be between 1 and 660 minutes (maximum 11 hours).'
            })
        try:
            minutes_val = int(self.daily_working_minutes)
        except (TypeError, ValueError):
            raise ValidationError({
                'daily_working_minutes': 'Daily working duration must be a valid integer between 1 and 660 minutes.'
            })
        if minutes_val < 1 or minutes_val > 660:
            raise ValidationError({
                'daily_working_minutes': 'Daily working duration must be between 1 and 660 minutes (maximum 11 hours).'
            })

    def clean(self):
        super().clean()
        self._validate_daily_working_minutes()

    def save(self, *args, **kwargs):
        self._validate_daily_working_minutes()
        super().save(*args, **kwargs)

    def get_weekly_off_set(self):
        if not self.weekly_off_days:
            return set()
        result = set()
        for item in self.weekly_off_days.split(','):
            cleaned = item.strip()
            if cleaned.isdigit():
                result.add(int(cleaned))
        return result

    @classmethod
    def get_for_user(cls, user):
        settings_obj, _ = cls.objects.get_or_create(user=user)
        return settings_obj


class AttendanceRecord(models.Model):
    LEAVE_STATUSES = ('company_leave', 'paid_leave', 'unpaid_leave')

    STATUS_CHOICES = [
        ('present', 'Present'),
        ('company_leave', 'Company Leave'),
        ('paid_leave', 'Paid Leave'),
        ('unpaid_leave', 'Unpaid Leave'),
        ('weekly_off', 'Weekly Off / Holiday'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='attendance_records',
    )
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='present')
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    leave_reason = models.TextField(blank=True, default='')
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date']
        verbose_name = "Attendance Record"
        verbose_name_plural = "Attendance Records"
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'date'],
                name='unique_attendance_record_per_user_date',
            ),
        ]

    @property
    def is_leave(self):
        return self.status in self.LEAVE_STATUSES

    def __str__(self):
        return f"{self.user} - {self.date}: {self.get_status_display()}"


class SaturdaySchedule(models.Model):
    SATURDAY_TYPE_CHOICES = [
        ('working', 'Working Saturday'),
        ('off', 'Off Saturday'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='saturday_schedules',
    )
    date = models.DateField(db_index=True)
    saturday_type = models.CharField(
        max_length=10,
        choices=SATURDAY_TYPE_CHOICES,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['date']
        verbose_name = "Saturday Schedule"
        verbose_name_plural = "Saturday Schedules"
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'date'],
                name='unique_saturday_schedule_per_user_date',
            ),
        ]

    def clean(self):
        super().clean()
        if self.date and self.date.weekday() != 5:
            raise ValidationError({'date': 'Only Saturday dates can be configured in SaturdaySchedule.'})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user} - {self.date}: {self.get_saturday_type_display()}"
