from django.contrib import admin
from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('date', 'status', 'check_in', 'check_out', 'updated_at')
    list_filter = ('status', 'date')
    search_fields = ('leave_reason', 'notes')
    ordering = ('-date',)


@admin.register(AttendanceSettings)
class AttendanceSettingsAdmin(admin.ModelAdmin):
    list_display = ('id', 'weekly_off_days', 'exclude_leave_from_target', 'updated_at')


@admin.register(SaturdaySchedule)
class SaturdayScheduleAdmin(admin.ModelAdmin):
    list_display = ('date', 'saturday_type', 'updated_at')
    list_filter = ('saturday_type', 'date')
    ordering = ('date',)
