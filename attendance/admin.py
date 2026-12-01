from django.contrib import admin
from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'status', 'check_in', 'check_out', 'updated_at')
    list_filter = ('status', 'date')
    search_fields = ('user__email', 'user__full_name', 'leave_reason', 'notes')
    ordering = ('-date',)


@admin.register(AttendanceSettings)
class AttendanceSettingsAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'weekly_off_days',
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
