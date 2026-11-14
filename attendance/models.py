from django.db import models


class AttendanceSettings(models.Model):
    """
    User settings for weekly off days and leave calculations.
    weekly_off_days stores comma-separated weekday integers (0=Monday, 6=Sunday).
    Default is Saturday and Sunday: '5,6'.
    """
    weekly_off_days = models.CharField(
        max_length=50,
        default='5,6',
        help_text="Comma-separated weekday integers (0=Mon, 6=Sun)"
    )
    exclude_leave_from_target = models.BooleanField(
        default=True,
        help_text="Whether leave days are excluded from working-hour target calculations"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Attendance Settings"
        verbose_name_plural = "Attendance Settings"

    def __str__(self):
        return f"Settings (Off days: {self.weekly_off_days}, Exclude leave: {self.exclude_leave_from_target})"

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
    def get_settings(cls):
        settings, _ = cls.objects.get_or_create(id=1)
        return settings


class AttendanceRecord(models.Model):
    STATUS_CHOICES = [
        ('present', 'Present'),
        ('leave', 'Leave'),
        ('weekly_off', 'Weekly Off / Holiday'),
    ]

    date = models.DateField(unique=True, db_index=True)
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

    def __str__(self):
        return f"{self.date}: {self.get_status_display()}"


class SaturdaySchedule(models.Model):
    SATURDAY_TYPE_CHOICES = [
        ('working', 'Working Saturday'),
        ('off', 'Off Saturday'),
    ]

    date = models.DateField(unique=True, db_index=True)
    saturday_type = models.CharField(
        max_length=10,
        choices=SATURDAY_TYPE_CHOICES
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['date']
        verbose_name = "Saturday Schedule"
        verbose_name_plural = "Saturday Schedules"

    def clean(self):
        super().clean()
        if self.date and self.date.weekday() != 5:
            from django.core.exceptions import ValidationError
            raise ValidationError({'date': 'Only Saturday dates can be configured in SaturdaySchedule.'})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.date}: {self.get_saturday_type_display()}"
