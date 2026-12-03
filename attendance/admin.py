from django import forms
from django.contrib import admin
from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule


class AttendanceSettingsAdminForm(forms.ModelForm):
    class Meta:
        model = AttendanceSettings
        fields = '__all__'

    def clean_daily_working_minutes(self):
        value = self.cleaned_data.get('daily_working_minutes')
        if value is None or value < 1 or value > 660:
            raise forms.ValidationError(
                'Daily working duration must be between 1 and 660 minutes (maximum 11 hours).'
            )
        return value


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'status', 'check_in', 'check_out', 'updated_at')
    list_filter = ('status', 'date')
    search_fields = ('user__email', 'user__full_name', 'leave_reason', 'notes')
    ordering = ('-date',)


@admin.register(AttendanceSettings)
class AttendanceSettingsAdmin(admin.ModelAdmin):
    form = AttendanceSettingsAdminForm
    list_display = (
        'user',
        'daily_working_minutes',
        'weekly_off_days',
        'default_login_enabled',
        'default_login_time',
        'default_logout_enabled',
        'default_logout_time',
        'updated_at',
    )
    search_fields = ('user__email', 'user__full_name')


@admin.register(SaturdaySchedule)
class SaturdayScheduleAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'saturday_type', 'updated_at')
    list_filter = ('saturday_type', 'date')
    search_fields = ('user__email', 'user__full_name')
    ordering = ('date',)
