from django import forms

from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule
from .services import (
    MAX_DAILY_MINUTES,
    get_current_date,
    get_current_datetime,
)

WEEKDAY_CHOICES = [
    ('0', 'Monday'),
    ('1', 'Tuesday'),
    ('2', 'Wednesday'),
    ('3', 'Thursday'),
    ('4', 'Friday'),
    ('5', 'Saturday'),
    ('6', 'Sunday'),
]


class AttendanceEntryForm(forms.ModelForm):
    class Meta:
        model = AttendanceRecord
        fields = ['status', 'check_in', 'check_out', 'leave_reason', 'notes']
        widgets = {
            'status': forms.Select(attrs={'class': 'form-select', 'id': 'id_status'}),
            'check_in': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time', 'id': 'id_check_in'}),
            'check_out': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time', 'id': 'id_check_out'}),
            'leave_reason': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'e.g. Sick leave, Personal work, Family emergency...',
                'id': 'id_leave_reason',
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Optional notes about this day...',
                'id': 'id_notes',
            }),
        }

    def __init__(self, *args, target_date=None, user=None, settings=None, apply_default_login=False, apply_default_logout=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.target_date = target_date if target_date is not None else get_current_date()
        self.user = user
        self.settings = settings
        self.apply_default_login = bool(apply_default_login)
        self.apply_default_logout = bool(apply_default_logout)

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get('status')
        check_in = cleaned_data.get('check_in')
        check_out = cleaned_data.get('check_out')
        leave_reason = cleaned_data.get('leave_reason')

        now_dt = get_current_datetime()
        today = now_dt.date()

        if status == 'present':
            # Apply confirmed Default Login from database when requested
            if (
                self.apply_default_login
                and check_in is None
                and self.settings is not None
                and self.settings.default_login_enabled
                and self.settings.default_login_time is not None
            ):
                check_in = self.settings.default_login_time
                cleaned_data['check_in'] = check_in

            # Apply confirmed Default Logout from database only when eligible
            if (
                self.apply_default_logout
                and check_in is not None
                and check_out is None
                and self.settings is not None
                and self.settings.default_logout_enabled
                and self.settings.default_logout_time is not None
            ):
                default_time = self.settings.default_logout_time
                if self.target_date < today or (self.target_date == today and now_dt.time() >= default_time):
                    check_out = default_time
                    cleaned_data['check_out'] = check_out

            # Require at least one of check_in or check_out
            if check_in is None and check_out is None:
                self.add_error(None, 'Please enter at least a Check-in time or a Check-out time.')
                return cleaned_data

            # Chronological check only when both values are present
            if check_in is not None and check_out is not None:
                if check_out <= check_in:
                    self.add_error('check_out', 'Check-out time must be later than Check-in time.')

        elif status in AttendanceRecord.LEAVE_STATUSES:
            cleaned_data['check_in'] = None
            cleaned_data['check_out'] = None
            if not leave_reason or not leave_reason.strip():
                self.add_error('leave_reason', 'Please provide a reason for taking leave.')

        elif status == 'weekly_off':
            cleaned_data['check_in'] = None
            cleaned_data['check_out'] = None

        return cleaned_data


class SaturdayScheduleForm(forms.ModelForm):
    class Meta:
        model = SaturdaySchedule
        fields = ['date', 'saturday_type']

    def clean_date(self):
        d = self.cleaned_data.get('date')
        if d and d.weekday() != 5:
            raise forms.ValidationError('Only Saturday dates can be classified.')
        return d


class AttendanceSettingsForm(forms.Form):
    working_hours = forms.IntegerField(
        required=True,
        min_value=0,
        max_value=11,
        label="Working Hours",
        error_messages={
            'required': 'Please enter working hours (0 to 11).',
            'invalid': 'Working hours must be a whole number.',
            'min_value': 'Working hours cannot be negative.',
            'max_value': 'Daily working duration cannot exceed 11 hours (660 minutes).',
        },
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'id': 'id_working_hours',
            'min': '0',
            'max': '11',
            'step': '1',
        }),
    )
    working_minutes = forms.IntegerField(
        required=True,
        min_value=0,
        max_value=59,
        label="Working Minutes",
        error_messages={
            'required': 'Please enter working minutes (0 to 59).',
            'invalid': 'Working minutes must be a whole number.',
            'min_value': 'Working minutes must be between 0 and 59.',
            'max_value': 'Working minutes must be between 0 and 59.',
        },
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'id': 'id_working_minutes',
            'min': '0',
            'max': '59',
            'step': '1',
        }),
    )
    weekly_off_days = forms.MultipleChoiceField(
        choices=WEEKDAY_CHOICES,
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'form-check-input'}),
        required=False,
        label="Weekly Off Days",
    )
    default_login_enabled = forms.BooleanField(
        required=False,
        label="Enable Default Login",
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_default_login_enabled'}),
    )
    default_login_time = forms.TimeField(
        required=False,
        label="Default Login Time",
        widget=forms.TimeInput(attrs={
            'class': 'form-control',
            'type': 'time',
            'id': 'id_default_login_time',
        }),
    )
    default_logout_enabled = forms.BooleanField(
        required=False,
        label="Enable Default Logout",
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_default_logout_enabled'}),
    )
    default_logout_time = forms.TimeField(
        required=False,
        label="Default Logout Time",
        widget=forms.TimeInput(attrs={
            'class': 'form-control',
            'type': 'time',
            'id': 'id_default_logout_time',
        }),
    )

    def __init__(self, *args, instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        if instance:
            target_mins = instance.daily_working_minutes if instance.daily_working_minutes is not None else 555
            self.fields['working_hours'].initial = target_mins // 60
            self.fields['working_minutes'].initial = target_mins % 60
            self.fields['weekly_off_days'].initial = [str(x) for x in instance.get_weekly_off_set()]
            self.fields['default_login_enabled'].initial = instance.default_login_enabled
            self.fields['default_login_time'].initial = instance.default_login_time
            self.fields['default_logout_enabled'].initial = instance.default_logout_enabled
            self.fields['default_logout_time'].initial = instance.default_logout_time

    def clean(self):
        cleaned_data = super().clean()
        working_hours = cleaned_data.get('working_hours')
        working_minutes = cleaned_data.get('working_minutes')
        login_enabled = cleaned_data.get('default_login_enabled')
        login_time = cleaned_data.get('default_login_time')
        enabled = cleaned_data.get('default_logout_enabled')
        logout_time = cleaned_data.get('default_logout_time')

        if working_hours is not None and working_minutes is not None:
            total_minutes = (working_hours * 60) + working_minutes
            if total_minutes <= 0:
                self.add_error(
                    None,
                    'Daily working duration must be greater than zero minutes.',
                )
            elif total_minutes > MAX_DAILY_MINUTES:
                self.add_error(
                    None,
                    'Daily working duration cannot exceed 11 hours (660 minutes).',
                )

        if login_enabled and login_time is None:
            self.add_error(
                'default_login_time',
                'Please configure a Default Login Time when Default Login is enabled.',
            )

        if enabled and logout_time is None:
            self.add_error(
                'default_logout_time',
                'Please configure a Default Logout Time when Default Logout is enabled.',
            )

        return cleaned_data

    def save(self, instance):
        working_hours = self.cleaned_data['working_hours']
        working_minutes = self.cleaned_data['working_minutes']
        instance.daily_working_minutes = (working_hours * 60) + working_minutes
        selected_days = self.cleaned_data.get('weekly_off_days', [])
        instance.weekly_off_days = ','.join(sorted(selected_days))
        instance.default_login_enabled = bool(self.cleaned_data.get('default_login_enabled'))
        instance.default_login_time = self.cleaned_data.get('default_login_time')
        instance.default_logout_enabled = bool(self.cleaned_data.get('default_logout_enabled'))
        instance.default_logout_time = self.cleaned_data.get('default_logout_time')
        instance.save()
        return instance
