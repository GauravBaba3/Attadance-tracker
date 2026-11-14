from django import forms
from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule
from .services import get_current_date, get_current_datetime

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
                'id': 'id_leave_reason'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Optional notes about today...',
                'id': 'id_notes'
            }),
        }

    def __init__(self, *args, target_date=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.target_date = target_date or get_current_date()

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get('status')
        check_in = cleaned_data.get('check_in')
        check_out = cleaned_data.get('check_out')
        leave_reason = cleaned_data.get('leave_reason')
        today = get_current_date()
        now_time = get_current_datetime().time()

        # Reject attendance for future dates
        if self.target_date > today:
            if status == 'present' or check_in or check_out:
                self.add_error(None, 'Attendance cannot be recorded for a future date.')
                return cleaned_data

        if status == 'present':
            if not check_in:
                self.add_error('check_in', 'Check-in time is required when marked Present.')
            elif self.target_date == today and check_in > now_time:
                self.add_error('check_in', 'Check-in time cannot be in the future for today\'s date.')

            # For past dates, check-out is required to complete attendance
            if self.target_date < today and not check_out:
                self.add_error('check_out', 'Check-out time is required for past attendance dates.')

            if check_in and check_out:
                if check_out <= check_in:
                    self.add_error('check_out', 'Check-out time must be later than Check-in time.')
                elif self.target_date == today and check_out > now_time:
                    self.add_error('check_out', 'Check-out time cannot be in the future for today\'s date. Leave check-out blank while attendance is in progress.')

        elif status == 'leave':
            # Clear check-in/out for leave
            cleaned_data['check_in'] = None
            cleaned_data['check_out'] = None
            if not leave_reason or not leave_reason.strip():
                self.add_error('leave_reason', 'Please provide a reason for taking leave.')

        elif status == 'weekly_off':
            # Clear check-in/out for weekly off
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
    weekly_off_days = forms.MultipleChoiceField(
        choices=WEEKDAY_CHOICES,
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'form-check-input'}),
        required=False,
        label="Weekly Off Days"
    )
    leave_policy = forms.ChoiceField(
        choices=[
            ('exclude', 'Exclude leave days from working-hour target (Recommended)'),
            ('include', 'Include leave days in working-hour target'),
        ],
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
        label="Leave Calculation Policy"
    )

    def __init__(self, *args, instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        if instance:
            initial_off = [str(x) for x in instance.get_weekly_off_set()]
            self.fields['weekly_off_days'].initial = initial_off
            self.fields['leave_policy'].initial = 'exclude' if instance.exclude_leave_from_target else 'include'

    def save(self, instance):
        selected_days = self.cleaned_data.get('weekly_off_days', [])
        instance.weekly_off_days = ','.join(sorted(selected_days))
        instance.exclude_leave_from_target = (self.cleaned_data.get('leave_policy') == 'exclude')
        instance.save()
        return instance
