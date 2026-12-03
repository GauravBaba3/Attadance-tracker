from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from .admin import AttendanceSettingsAdminForm
from .forms import AttendanceEntryForm, AttendanceSettingsForm
from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule
from .services import (
    DAILY_TARGET_MINUTES,
    MAX_DAILY_MINUTES,
    TIMEZONE_KOLKATA,
    calculate_daily_summary,
    calculate_daily_working_minutes,
    calculate_expected_checkout,
    calculate_monthly_summary,
    calculate_weekly_summary,
    format_duration,
    get_month_calendar_days,
    get_recent_time_suggestions,
    is_day_eligible_for_target,
)

User = get_user_model()


class DailyCalculationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='daily@example.com', full_name='Daily User', password='StrongPass!234')
        self.settings = AttendanceSettings.get_for_user(self.user)

    def test_anytime_working_calculation_and_max_limit(self):
        self.assertEqual(calculate_daily_working_minutes(time(8, 0), time(18, 0)), 600)
        self.assertEqual(calculate_daily_working_minutes(time(9, 0), time(18, 15)), 555)
        self.assertEqual(calculate_daily_working_minutes(time(8, 30), time(19, 30)), 660)
        self.assertEqual(calculate_daily_working_minutes(time(9, 0), time(20, 0)), 660)
        self.assertEqual(calculate_daily_working_minutes(time(7, 0), time(8, 0)), 60)
        self.assertEqual(calculate_daily_working_minutes(time(19, 45), time(20, 30)), 45)
        self.assertEqual(calculate_daily_working_minutes(time(17, 0), time(9, 0)), 0)
        self.assertEqual(calculate_daily_working_minutes(time(9, 0), time(9, 0)), 0)

    def test_daily_summary_below_and_above_target(self):
        d = date(2026, 11, 10)
        rec_below = AttendanceRecord(user=self.user, date=d, status='present', check_in=time(8, 30), check_out=time(17, 0))
        sum_below = calculate_daily_summary(d, rec_below, self.settings)
        self.assertEqual(sum_below['worked_minutes'], 510)
        self.assertEqual(sum_below['remaining_minutes'], 45)
        self.assertEqual(sum_below['status_label'], 'Below Target')

        rec_extra = AttendanceRecord(user=self.user, date=d, status='present', check_in=time(8, 30), check_out=time(18, 30))
        sum_extra = calculate_daily_summary(d, rec_extra, self.settings)
        self.assertEqual(sum_extra['worked_minutes'], 600)
        self.assertEqual(sum_extra['extra_minutes'], 45)
        self.assertEqual(sum_extra['status_label'], 'Target Achieved')

    def test_incomplete_present_never_calculates_live_or_past_hours(self):
        today = date(2026, 11, 14)
        simulated_now = datetime(2026, 11, 14, 14, 0, tzinfo=TIMEZONE_KOLKATA)

        # Today with Check-in only: must NOT calculate live progress
        rec_in_only = AttendanceRecord(user=self.user, date=today, status='present', check_in=time(9, 0), check_out=None)
        sum_in_only = calculate_daily_summary(today, rec_in_only, self.settings, current_dt=simulated_now)
        self.assertFalse(sum_in_only['is_in_progress'])
        self.assertEqual(sum_in_only['worked_minutes'], 0)
        self.assertEqual(sum_in_only['required_minutes'], 0)
        self.assertEqual(sum_in_only['status_label'], 'Checkout Missing')
        self.assertEqual(sum_in_only['missing_time_message'], "This day's Check-out has not been entered yet.")

        # Past date with Check-out only
        past_date = date(2026, 11, 10)
        rec_out_only = AttendanceRecord(user=self.user, date=past_date, status='present', check_in=None, check_out=time(18, 0))
        sum_out_only = calculate_daily_summary(past_date, rec_out_only, self.settings, current_dt=simulated_now)
        self.assertEqual(sum_out_only['worked_minutes'], 0)
        self.assertEqual(sum_out_only['required_minutes'], 0)
        self.assertEqual(sum_out_only['status_label'], 'Check-in Missing')
        self.assertEqual(sum_out_only['missing_time_message'], "This day's Check-in has not been entered yet.")


class WeeklyMonthlyAndLeaveCalculationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='calc@example.com', full_name='Calc User', password='StrongPass!234')
        self.settings = AttendanceSettings.get_for_user(self.user)

    def test_format_duration_and_calendar_days(self):
        self.assertEqual(format_duration(555), '09h 15m')
        self.assertEqual(format_duration(-75), '-01h 15m')
        self.assertEqual(format_duration(45, show_sign=True), '+00h 45m')
        self.assertEqual(len(get_month_calendar_days(2025, 2)), 28)
        self.assertEqual(len(get_month_calendar_days(2028, 2)), 29)

    def test_unrecorded_and_incomplete_dates_excluded_from_targets_and_averages(self):
        # Nov 2 (Mon) complete 8h (480m), Nov 3 (Tue) complete 10h30m (630m),
        # Nov 4 (Wed) incomplete check-in only, Nov 5 (Thu) incomplete check-out only, Nov 6 (Fri) unrecorded
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 2), status='present', check_in=time(8, 30), check_out=time(16, 30))
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 3), status='present', check_in=time(8, 30), check_out=time(19, 0))
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 4), status='present', check_in=time(9, 0), check_out=None)
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 5), status='present', check_in=None, check_out=time(18, 0))

        simulated_now = datetime(2026, 11, 13, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        summary = calculate_monthly_summary(2026, 11, self.user, self.settings, current_dt=simulated_now)

        # Only Nov 2 and Nov 3 count (no projection for future days, no penalty for Nov 4/5/6)
        self.assertEqual(summary['total_eligible_days'], 2)
        self.assertEqual(summary['total_actual_worked_minutes'], 1110)
        self.assertEqual(summary['total_monthly_target_minutes'], 1110)
        self.assertEqual(summary['monthly_avg_minutes'], 555)
        self.assertEqual(summary['monthly_balance_minutes'], 0)
        self.assertEqual(len(summary['incomplete_records']), 2)

    def test_empty_attendance_period(self):
        simulated_now = datetime(2026, 11, 15, 12, 0, tzinfo=TIMEZONE_KOLKATA)
        summary = calculate_monthly_summary(2026, 11, self.user, self.settings, current_dt=simulated_now)
        self.assertEqual(summary['total_eligible_days'], 0)
        self.assertEqual(summary['total_actual_worked_minutes'], 0)
        self.assertEqual(summary['total_monthly_target_minutes'], 0)
        self.assertEqual(summary['monthly_avg_minutes'], 0)
        self.assertEqual(summary['monthly_balance_minutes'], 0)

    def test_all_three_leave_categories_excluded_and_summarized(self):
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 2), status='present', check_in=time(9, 0), check_out=time(18, 15))
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 3), status='company_leave', leave_reason='Diwali Holiday')
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 4), status='paid_leave', leave_reason='Vacation')
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 5), status='unpaid_leave', leave_reason='Personal Leave')

        simulated_now = datetime(2026, 11, 10, 12, 0, tzinfo=TIMEZONE_KOLKATA)
        summary = calculate_monthly_summary(2026, 11, self.user, self.settings, current_dt=simulated_now)

        self.assertEqual(summary['total_eligible_days'], 1)
        self.assertEqual(summary['total_actual_worked_minutes'], 555)
        self.assertEqual(summary['total_monthly_target_minutes'], 555)
        self.assertEqual(summary['monthly_avg_minutes'], 555)
        self.assertEqual(summary['monthly_balance_minutes'], 0)
        self.assertEqual(summary['total_leave_days'], 3)
        self.assertEqual(summary['leave_counts_by_type'], {
            'company_leave': 1,
            'paid_leave': 1,
            'unpaid_leave': 1,
        })
        labels = [item['label'] for item in summary['leave_records']]
        self.assertEqual(labels, ['Company Leave', 'Paid Leave', 'Unpaid Leave'])


class SaturdayScheduleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='sat@example.com', full_name='Sat User', password='StrongPass!234')
        self.settings = AttendanceSettings.get_for_user(self.user)

    def test_working_off_and_not_set_saturday_rules(self):
        sat_work = date(2026, 11, 7)
        sat_off = date(2026, 11, 14)
        sat_not_set = date(2026, 11, 21)
        sat_work_leave = date(2026, 11, 28)

        SaturdaySchedule.objects.create(user=self.user, date=sat_work, saturday_type='working')
        SaturdaySchedule.objects.create(user=self.user, date=sat_off, saturday_type='off')
        SaturdaySchedule.objects.create(user=self.user, date=sat_work_leave, saturday_type='working')

        # Complete Present on Working Sat (555m)
        AttendanceRecord.objects.create(user=self.user, date=sat_work, status='present', check_in=time(9, 0), check_out=time(18, 15))
        # Complete Present on Off Sat (300m -> extra credit, excluded from avg!)
        AttendanceRecord.objects.create(user=self.user, date=sat_off, status='present', check_in=time(9, 0), check_out=time(14, 0))
        # Complete Present on Not Set Sat (480m -> excluded completely until classified)
        AttendanceRecord.objects.create(user=self.user, date=sat_not_set, status='present', check_in=time(9, 0), check_out=time(17, 0))
        # Paid Leave on Working Sat -> excluded from target/avg, visible in leave summary
        AttendanceRecord.objects.create(user=self.user, date=sat_work_leave, status='paid_leave', leave_reason='Family event')

        simulated_now = datetime(2026, 11, 30, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        summary = calculate_monthly_summary(2026, 11, self.user, self.settings, current_dt=simulated_now)

        # Eligible: only sat_work (1 day). Worked: 555 + 300 (Off Sat extra credit) = 855.
        # Avg: 555 / 1 = 555 (Off Sat 300m excluded from avg numerator & denominator).
        # Balance: 855 - 555 = +300.
        self.assertEqual(summary['total_eligible_days'], 1)
        self.assertEqual(summary['total_actual_worked_minutes'], 855)
        self.assertEqual(summary['monthly_avg_minutes'], 555)
        self.assertEqual(summary['monthly_balance_minutes'], 300)
        self.assertEqual(summary['total_leave_days'], 1)

        # Reclassify Not Set Sat as Working -> recalculates immediately using existing record (480m)
        SaturdaySchedule.objects.create(user=self.user, date=sat_not_set, saturday_type='working')
        summary_after = calculate_monthly_summary(2026, 11, self.user, self.settings, current_dt=simulated_now)
        self.assertEqual(summary_after['total_eligible_days'], 2)
        self.assertEqual(summary_after['total_actual_worked_minutes'], 855 + 480)
        self.assertEqual(summary_after['monthly_avg_minutes'], round((555 + 480) / 2))

    def test_working_saturday_incomplete_present_excluded(self):
        sat = date(2026, 11, 7)
        SaturdaySchedule.objects.create(user=self.user, date=sat, saturday_type='working')
        rec = AttendanceRecord.objects.create(user=self.user, date=sat, status='present', check_in=time(9, 0), check_out=None)
        self.assertFalse(is_day_eligible_for_target(sat, rec, self.settings))

    def test_saturday_schedule_rejects_non_saturday(self):
        sched = SaturdaySchedule(user=self.user, date=date(2026, 11, 8), saturday_type='working')
        with self.assertRaises(ValidationError):
            sched.full_clean()


class PastDateValidationAndIndependentFieldsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='val@example.com', full_name='Val User', password='StrongPass!234')
        self.settings = AttendanceSettings.get_for_user(self.user)
        self.client = Client()
        self.client.force_login(self.user)

    @patch('attendance.forms.get_current_datetime')
    def test_future_times_and_future_dates_including_weekly_off_accepted(self, mock_now):
        # Current time: 1 Dec 2026, 10:00 AM IST
        mock_now.return_value = datetime(2026, 12, 1, 10, 0, tzinfo=TIMEZONE_KOLKATA)

        # Past date 30 Nov 2026 with 09:00 AM - 06:00 PM must succeed
        form_past = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '09:00', 'check_out': '18:00'},
            target_date=date(2026, 11, 30),
            user=self.user,
            settings=self.settings,
        )
        self.assertTrue(form_past.is_valid(), form_past.errors)

        # Today's future check-in (11:00 AM > 10:00 AM) accepted
        form_today_in = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '11:00', 'check_out': ''},
            target_date=date(2026, 12, 1),
            user=self.user,
            settings=self.settings,
        )
        self.assertTrue(form_today_in.is_valid(), form_today_in.errors)

        # Today's future check-out (06:00 PM > 10:00 AM) accepted
        form_today_out = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '09:00', 'check_out': '18:00'},
            target_date=date(2026, 12, 1),
            user=self.user,
            settings=self.settings,
        )
        self.assertTrue(form_today_out.is_valid(), form_today_out.errors)

        # Future calendar date accepted for present, leave, and weekly_off (e.g. festival)
        form_future_present = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '09:00', 'check_out': '18:00'},
            target_date=date(2026, 12, 2),
            user=self.user,
            settings=self.settings,
        )
        self.assertTrue(form_future_present.is_valid(), form_future_present.errors)

        res_future_off = self.client.post(reverse('entry_date', kwargs={'date_str': '2026-12-25'}), {
            'status': 'weekly_off',
            'notes': 'Christmas Festival',
        }, follow=True)
        self.assertEqual(res_future_off.status_code, 200)
        rec_festival = AttendanceRecord.objects.get(user=self.user, date=date(2026, 12, 25))
        self.assertEqual(rec_festival.status, 'weekly_off')
        self.assertEqual(rec_festival.notes, 'Christmas Festival')

    @patch('attendance.forms.get_current_datetime')
    def test_ist_midnight_boundary_allows_past_and_today_entries(self, mock_now):
        # 2026-12-01 00:15 IST (UTC is still 2026-11-30 18:45)
        mock_now.return_value = datetime(2026, 12, 1, 0, 15, tzinfo=TIMEZONE_KOLKATA)

        form_nov30 = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '09:00', 'check_out': '18:00'},
            target_date=date(2026, 11, 30),
            user=self.user,
            settings=self.settings,
        )
        self.assertTrue(form_nov30.is_valid())

        form_dec1_later = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '09:30', 'check_out': '17:30'},
            target_date=date(2026, 12, 1),
            user=self.user,
            settings=self.settings,
        )
        self.assertTrue(form_dec1_later.is_valid(), form_dec1_later.errors)

    @patch('attendance.forms.get_current_datetime')
    @patch('attendance.views.get_current_datetime')
    def test_independent_checkin_checkout_and_both_empty_rejected(self, mock_view_now, mock_form_now):
        fixed_now = datetime(2026, 12, 1, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        mock_view_now.return_value = fixed_now
        mock_form_now.return_value = fixed_now

        # Check-in only saves
        res_in = self.client.post(reverse('entry_date', kwargs={'date_str': '2026-11-25'}), {
            'status': 'present',
            'check_in': '09:00',
            'check_out': '',
        }, follow=True)
        self.assertEqual(res_in.status_code, 200)
        self.assertContains(res_in, 'Checkout Missing')
        self.assertContains(res_in, "This day&#x27;s Check-out has not been entered yet.")

        # Check-out only saves
        res_out = self.client.post(reverse('entry_date', kwargs={'date_str': '2026-11-26'}), {
            'status': 'present',
            'check_in': '',
            'check_out': '18:30',
        }, follow=True)
        self.assertEqual(res_out.status_code, 200)
        self.assertContains(res_out, 'Check-in Missing')
        self.assertContains(res_out, "This day&#x27;s Check-in has not been entered yet.")

        # Both empty rejected
        form_empty = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '', 'check_out': ''},
            target_date=date(2026, 11, 27),
            user=self.user,
            settings=self.settings,
        )
        self.assertFalse(form_empty.is_valid())
        self.assertTrue(form_empty.non_field_errors())

        # Invalid chronological order rejected
        form_order = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '18:00', 'check_out': '09:00'},
            target_date=date(2026, 11, 27),
            user=self.user,
            settings=self.settings,
        )
        self.assertFalse(form_order.is_valid())
        self.assertIn('check_out', form_order.errors)

    def test_invalid_date_url_does_not_silently_fallback(self):
        res = self.client.get('/entry/not-a-valid-date/')
        self.assertEqual(res.status_code, 400)
        self.assertContains(res, 'Invalid date', status_code=400)


class DefaultLogoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='dl@example.com', full_name='DL User', password='StrongPass!234')
        self.settings = AttendanceSettings.get_for_user(self.user)
        self.client = Client()
        self.client.force_login(self.user)

    def test_settings_validation_and_persistence_across_sessions(self):
        # Before 08:30 AM and after 07:30 PM default login/logout times are accepted
        form_unrestricted = AttendanceSettingsForm(
            data={
                'working_hours': '9',
                'working_minutes': '15',
                'weekly_off_days': ['6'],
                'default_login_enabled': True,
                'default_login_time': '08:00',
                'default_logout_enabled': True,
                'default_logout_time': '20:00',
            },
            instance=self.settings,
        )
        self.assertTrue(form_unrestricted.is_valid(), form_unrestricted.errors)

        # Enabling default login or logout without time is rejected
        form_missing_login = AttendanceSettingsForm(
            data={
                'working_hours': '9',
                'working_minutes': '15',
                'weekly_off_days': ['6'],
                'default_login_enabled': True,
                'default_login_time': '',
            },
            instance=self.settings,
        )
        self.assertFalse(form_missing_login.is_valid())
        self.assertIn('default_login_time', form_missing_login.errors)

        form_missing = AttendanceSettingsForm(
            data={
                'working_hours': '9',
                'working_minutes': '15',
                'weekly_off_days': ['6'],
                'default_logout_enabled': True,
                'default_logout_time': '',
            },
            instance=self.settings,
        )
        self.assertFalse(form_missing.is_valid())
        self.assertIn('default_logout_time', form_missing.errors)

        # Valid save for both default login & default logout persists across logout & login
        res = self.client.post(reverse('settings'), {
            'working_hours': '9',
            'working_minutes': '15',
            'weekly_off_days': ['6'],
            'default_login_enabled': 'on',
            'default_login_time': '08:00',
            'default_logout_enabled': 'on',
            'default_logout_time': '20:15',
        }, follow=True)
        self.assertContains(res, 'Settings updated successfully')

        self.client.post(reverse('logout'))
        self.client.post(reverse('login'), {'email': 'dl@example.com', 'password': 'StrongPass!234'})
        self.settings.refresh_from_db()
        self.assertTrue(self.settings.default_login_enabled)
        self.assertEqual(self.settings.default_login_time, time(8, 0))
        self.assertTrue(self.settings.default_logout_enabled)
        self.assertEqual(self.settings.default_logout_time, time(20, 15))

    def test_default_login_application_and_manual_preservation(self):
        self.settings.default_login_enabled = True
        self.settings.default_login_time = time(8, 15)
        self.settings.save()

        # Without confirmation flag, missing check_in stays empty
        self.client.post(reverse('entry_date', kwargs={'date_str': '2026-11-26'}), {
            'status': 'present',
            'check_in': '',
            'check_out': '18:00',
            'apply_default_login': '0',
        })
        rec_unconfirmed = AttendanceRecord.objects.get(user=self.user, date=date(2026, 11, 26))
        self.assertIsNone(rec_unconfirmed.check_in)

        # With confirmation flag, DB default_login_time is applied (works before 08:30 AM)
        self.client.post(reverse('entry_date', kwargs={'date_str': '2026-11-26'}), {
            'status': 'present',
            'check_in': '',
            'check_out': '18:00',
            'apply_default_login': '1',
        })
        rec_confirmed = AttendanceRecord.objects.get(user=self.user, date=date(2026, 11, 26))
        self.assertEqual(rec_confirmed.check_in, time(8, 15))

        # Manual check_in is never overwritten
        self.client.post(reverse('entry_date', kwargs={'date_str': '2026-11-25'}), {
            'status': 'present',
            'check_in': '09:30',
            'check_out': '18:30',
            'apply_default_login': '1',
        })
        rec_manual = AttendanceRecord.objects.get(user=self.user, date=date(2026, 11, 25))
        self.assertEqual(rec_manual.check_in, time(9, 30))

    @patch('attendance.forms.get_current_datetime')
    @patch('attendance.views.get_current_datetime')
    def test_default_logout_application_restrictions_and_live_cutoff(self, mock_view_now, mock_form_now):
        self.settings.default_logout_enabled = True
        self.settings.default_logout_time = time(18, 30)
        self.settings.save()

        # Today at 10:00 AM (< 18:30): must NOT apply default logout even if flag sent
        morning_now = datetime(2026, 12, 1, 10, 0, tzinfo=TIMEZONE_KOLKATA)
        mock_view_now.return_value = morning_now
        mock_form_now.return_value = morning_now

        self.client.post(reverse('entry_date', kwargs={'date_str': '2026-12-01'}), {
            'status': 'present',
            'check_in': '09:00',
            'check_out': '',
            'apply_default_logout': '1',
        })
        rec_today = AttendanceRecord.objects.get(user=self.user, date=date(2026, 12, 1))
        self.assertIsNone(rec_today.check_out)

        # Past date without confirmation (apply_default_logout=0) saves incomplete without default
        self.client.post(reverse('entry_date', kwargs={'date_str': '2026-11-30'}), {
            'status': 'present',
            'check_in': '09:00',
            'check_out': '',
            'apply_default_logout': '0',
        })
        rec_unconfirmed = AttendanceRecord.objects.get(user=self.user, date=date(2026, 11, 30))
        self.assertIsNone(rec_unconfirmed.check_out)

        # Past date WITH confirmation applies DB time (ignores any forged client value)
        self.client.post(reverse('entry_date', kwargs={'date_str': '2026-11-30'}), {
            'status': 'present',
            'check_in': '09:00',
            'check_out': '',
            'apply_default_logout': '1',
            'default_logout_time': '23:59',
        })
        rec_confirmed = AttendanceRecord.objects.get(user=self.user, date=date(2026, 11, 30))
        self.assertEqual(rec_confirmed.check_out, time(18, 30))

        # Manual check_out is NEVER overwritten
        self.client.post(reverse('entry_date', kwargs={'date_str': '2026-11-29'}), {
            'status': 'present',
            'check_in': '09:00',
            'check_out': '17:00',
            'apply_default_logout': '1',
        })
        rec_manual = AttendanceRecord.objects.get(user=self.user, date=date(2026, 11, 29))
        self.assertEqual(rec_manual.check_out, time(17, 0))

        # Leave and Weekly Off never trigger Default Logout
        self.client.post(reverse('entry_date', kwargs={'date_str': '2026-11-28'}), {
            'status': 'paid_leave',
            'leave_reason': 'Rest',
            'apply_default_logout': '1',
        })
        rec_leave = AttendanceRecord.objects.get(user=self.user, date=date(2026, 11, 28))
        self.assertIsNone(rec_leave.check_out)


class HistoricalTimeSuggestionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='sug@example.com', full_name='Sug User', password='StrongPass!234')
        self.client = Client()
        self.client.force_login(self.user)

    def test_suggestions_seven_day_window_dedup_and_exclusions(self):
        target = date(2026, 11, 20)
        # Outside 7-day window (8 days prior: Nov 12) -> excluded
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 12), status='present', check_in=time(8, 30), check_out=time(17, 0))
        # Target date itself -> excluded
        AttendanceRecord.objects.create(user=self.user, date=target, status='present', check_in=time(10, 0), check_out=time(19, 0))
        # Leave & Weekly Off inside window -> excluded
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 19), status='company_leave', leave_reason='Holiday')
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 18), status='weekly_off')
        # Valid records inside [Nov 13 .. Nov 19], with duplicates
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 17), status='present', check_in=time(9, 15), check_out=time(18, 30))
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 16), status='present', check_in=time(9, 0), check_out=time(18, 30))
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 15), status='present', check_in=time(9, 15), check_out=None)
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 14), status='present', check_in=time(8, 45), check_out=time(18, 0))
        AttendanceRecord.objects.create(user=self.user, date=date(2026, 11, 13), status='present', check_in=time(8, 50), check_out=time(17, 45))

        suggestions = get_recent_time_suggestions(self.user, target, limit=5)
        self.assertEqual([x['value'] for x in suggestions['check_in']], ['09:15', '09:00', '08:45', '08:50'])
        self.assertEqual([x['value'] for x in suggestions['check_out']], ['18:30', '18:00', '17:45'])

        res = self.client.get(reverse('entry_date', kwargs={'date_str': '2026-11-20'}))
        self.assertContains(res, 'time-suggestion-chip')
        self.assertNotContains(res, '08:30 AM</button>')

        # Empty history shows no suggestions
        other = User.objects.create_user(email='empty@example.com', full_name='Empty', password='StrongPass!234')
        self.client.force_login(other)
        res_empty = self.client.get(reverse('entry_date', kwargs={'date_str': '2026-11-20'}))
        self.assertNotContains(res_empty, 'time-suggestion-chip')


class MultiUserIsolationTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(email='usera@example.com', full_name='User A', password='StrongPass!234')
        self.user_b = User.objects.create_user(email='userb@example.com', full_name='User B', password='StrongPass!234')
        self.settings_a = AttendanceSettings.get_for_user(self.user_a)
        self.settings_b = AttendanceSettings.get_for_user(self.user_b)
        self.client_a = Client()
        self.client_b = Client()
        self.client_a.force_login(self.user_a)
        self.client_b.force_login(self.user_b)

    def test_same_date_allowed_and_data_strictly_isolated(self):
        d = date(2026, 11, 10)
        AttendanceRecord.objects.create(user=self.user_a, date=d, status='present', check_in=time(9, 0), check_out=time(18, 15), notes='A private note')
        AttendanceRecord.objects.create(user=self.user_b, date=d, status='paid_leave', leave_reason='B private leave')

        # User A and User B have independent Default Logout & Saturday Schedules
        self.settings_a.default_logout_enabled = True
        self.settings_a.default_logout_time = time(18, 30)
        self.settings_a.save()

        sat = date(2026, 11, 14)
        SaturdaySchedule.objects.create(user=self.user_a, date=sat, saturday_type='working')
        SaturdaySchedule.objects.create(user=self.user_b, date=sat, saturday_type='off')

        # User A views entry & analytics: sees only A's data
        res_a_entry = self.client_a.get(reverse('entry_date', kwargs={'date_str': '2026-11-10'}))
        self.assertContains(res_a_entry, 'A private note')
        self.assertNotContains(res_a_entry, 'B private leave')

        res_a_analytics = self.client_a.get(reverse('analytics') + '?year=2026&month=11')
        self.assertEqual(res_a_analytics.context['monthly']['total_actual_worked_minutes'], 555)
        self.assertEqual(res_a_analytics.context['monthly']['total_leave_days'], 0)
        self.assertEqual(res_a_analytics.context['saturday_summary']['working'], 1)
        self.assertEqual(res_a_analytics.context['saturday_summary']['off'], 0)

        # User B views analytics & settings: sees only B's data
        res_b_analytics = self.client_b.get(reverse('analytics') + '?year=2026&month=11')
        self.assertEqual(res_b_analytics.context['monthly']['total_actual_worked_minutes'], 0)
        self.assertEqual(res_b_analytics.context['monthly']['total_leave_days'], 1)
        self.assertEqual(res_b_analytics.context['saturday_summary']['working'], 0)
        self.assertEqual(res_b_analytics.context['saturday_summary']['off'], 1)

        res_b_settings = self.client_b.get(reverse('settings'))
        self.assertFalse(res_b_settings.context['form'].fields['default_logout_enabled'].initial)

        # User A saving/updating date d does not modify User B's record
        self.client_a.post(reverse('entry_date', kwargs={'date_str': '2026-11-10'}), {
            'status': 'present',
            'check_in': '08:30',
            'check_out': '17:45',
            'notes': 'A updated note',
        })
        rec_b = AttendanceRecord.objects.get(user=self.user_b, date=d)
        self.assertEqual(rec_b.status, 'paid_leave')
        self.assertEqual(rec_b.leave_reason, 'B private leave')

        # Duplicate record for SAME user+date still rejected
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AttendanceRecord.objects.create(user=self.user_a, date=d, status='weekly_off')

        # Saturday schedule view POST is user-scoped
        res_sat = self.client_a.post(
            reverse('saturday_schedule'),
            {'date': '2026-11-21', 'saturday_type': 'working'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(res_sat.status_code, 200)
        self.assertTrue(SaturdaySchedule.objects.filter(user=self.user_a, date=date(2026, 11, 21), saturday_type='working').exists())
        self.assertFalse(SaturdaySchedule.objects.filter(user=self.user_b, date=date(2026, 11, 21)).exists())

    def test_health_endpoint_remains_public(self):
        anon = Client()
        res = anon.get('/health/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json().get('status'), 'ok')


class DailyWorkingHoursSettingsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='dwh@example.com', full_name='DWH User', password='StrongPass!234')
        self.other_user = User.objects.create_user(email='dwh2@example.com', full_name='DWH User 2', password='StrongPass!234')
        self.client = Client()
        self.client.force_login(self.user)

    def test_new_user_receives_555_minutes_default(self):
        settings = AttendanceSettings.get_for_user(self.user)
        self.assertEqual(settings.daily_working_minutes, 555)
        self.assertEqual(settings.daily_working_hours_part, 9)
        self.assertEqual(settings.daily_working_minutes_part, 15)

    def test_valid_durations_save_and_persist_across_sessions(self):
        for hours, mins, expected in [(8, 0, 480), (9, 15, 555), (10, 30, 630), (11, 0, 660)]:
            res = self.client.post(reverse('settings'), {
                'working_hours': str(hours),
                'working_minutes': str(mins),
                'weekly_off_days': ['6'],
            }, follow=True)
            self.assertEqual(res.status_code, 200)
            self.assertContains(res, 'Settings updated successfully')
            settings = AttendanceSettings.get_for_user(self.user)
            self.assertEqual(settings.daily_working_minutes, expected)

        # Persist across logout & login (ending at 11h 00m = 660m)
        self.client.post(reverse('logout'))
        self.client.post(reverse('login'), {'email': 'dwh@example.com', 'password': 'StrongPass!234'})
        res_settings = self.client.get(reverse('settings'))
        self.assertContains(res_settings, '11h 00m')
        self.assertEqual(AttendanceSettings.get_for_user(self.user).daily_working_minutes, 660)

    def test_invalid_durations_rejected_across_form_model_and_admin(self):
        settings = AttendanceSettings.get_for_user(self.user)

        invalid_payloads = [
            {'working_hours': '11', 'working_minutes': '15'},   # > 660
            {'working_hours': '12', 'working_minutes': '0'},    # > 11h
            {'working_hours': '0', 'working_minutes': '0'},     # 0 total
            {'working_hours': '9', 'working_minutes': '60'},    # minutes > 59
            {'working_hours': '9', 'working_minutes': '-1'},    # negative minutes
            {'working_hours': '-1', 'working_minutes': '30'},   # negative hours
            {'working_hours': '', 'working_minutes': '15'},     # empty hours
            {'working_hours': '9', 'working_minutes': ''},      # empty minutes
            {'working_hours': 'abc', 'working_minutes': '15'},  # non-numeric
        ]
        for payload in invalid_payloads:
            form = AttendanceSettingsForm(data={**payload, 'weekly_off_days': ['6']}, instance=settings)
            self.assertFalse(form.is_valid(), f"Expected invalid form for {payload}")

        # Model-level validation rejects 0 and > 660 even on direct save()
        for bad_val in (0, 661):
            settings.daily_working_minutes = bad_val
            with self.assertRaises(ValidationError):
                settings.full_clean()
            with self.assertRaises(ValidationError):
                settings.save()

        # Django Admin form rejects < 1 and > 660
        for bad_val in (0, 661):
            admin_form = AttendanceSettingsAdminForm(
                data={
                    'user': self.user.pk,
                    'weekly_off_days': '5,6',
                    'default_logout_enabled': False,
                    'daily_working_minutes': bad_val,
                },
                instance=AttendanceSettings.get_for_user(self.user),
            )
            self.assertFalse(admin_form.is_valid())
            self.assertIn('daily_working_minutes', admin_form.errors)

    def test_two_users_configure_different_working_durations_independently(self):
        self.client.post(reverse('settings'), {
            'working_hours': '8',
            'working_minutes': '0',
            'weekly_off_days': ['6'],
        })
        client_two = Client()
        client_two.force_login(self.other_user)
        client_two.post(reverse('settings'), {
            'working_hours': '10',
            'working_minutes': '30',
            'weekly_off_days': ['6'],
        })
        self.assertEqual(AttendanceSettings.get_for_user(self.user).daily_working_minutes, 480)
        self.assertEqual(AttendanceSettings.get_for_user(self.other_user).daily_working_minutes, 630)


class MigrationBackfillTests(TransactionTestCase):
    def test_0002_migration_backfills_existing_rows_with_555(self):
        executor = MigrationExecutor(connection)
        migrate_from = [('attendance', '0001_initial')]
        migrate_to = [('attendance', '0002_attendancesettings_daily_working_minutes')]

        executor.migrate(migrate_from)
        old_apps = executor.loader.project_state(migrate_from).apps
        OldUser = old_apps.get_model('accounts', 'User')
        OldSettings = old_apps.get_model('attendance', 'AttendanceSettings')
        u = OldUser.objects.create(email='pre_mig@example.com', full_name='Pre Mig', password='!')
        OldSettings.objects.create(user_id=u.id, weekly_off_days='5,6')

        executor.loader.build_graph()
        executor.migrate(migrate_to)
        new_apps = executor.loader.project_state(migrate_to).apps
        NewSettings = new_apps.get_model('attendance', 'AttendanceSettings')
        migrated = NewSettings.objects.get(user_id=u.id)
        self.assertEqual(migrated.daily_working_minutes, 555)


class ExpectedCheckoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='eco@example.com', full_name='ECO User', password='StrongPass!234')
        self.settings = AttendanceSettings.get_for_user(self.user)
        self.client = Client()
        self.client.force_login(self.user)

    def test_expected_checkout_calculations_without_window_restriction(self):
        res1 = calculate_expected_checkout(time(9, 36), 555)
        self.assertEqual(res1['time_display'], '06:51 PM')
        self.assertFalse(res1['is_outside_window'])

        res2 = calculate_expected_checkout(time(9, 0), 480)
        self.assertEqual(res2['time_display'], '05:00 PM')
        self.assertFalse(res2['is_outside_window'])

        res3 = calculate_expected_checkout(time(10, 30), 555)
        self.assertEqual(res3['time_display'], '07:45 PM')
        self.assertFalse(res3['is_outside_window'])
        self.assertEqual(res3['warning_message'], '')

    def test_entry_page_renders_preview_only_and_never_populates_checkout(self):
        AttendanceRecord.objects.create(
            user=self.user,
            date=date(2026, 11, 24),
            status='present',
            check_in=time(10, 30),
            check_out=None,
        )
        res = self.client.get(reverse('entry_date', kwargs={'date_str': '2026-11-24'}))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Today Checkout Time')
        self.assertContains(res, '07:45 PM')
        self.assertNotContains(res, 'Expected checkout falls outside the configured working window')
        self.assertIsNone(res.context['form'].initial.get('check_out'))
        self.assertContains(res, 'data-daily-working-minutes="555"')

        # Manual check_out stays preserved
        AttendanceRecord.objects.create(
            user=self.user,
            date=date(2026, 11, 23),
            status='present',
            check_in=time(9, 36),
            check_out=time(18, 0),
        )
        res_manual = self.client.get(reverse('entry_date', kwargs={'date_str': '2026-11-23'}))
        self.assertContains(res_manual, '06:51 PM')
        self.assertEqual(res_manual.context['record'].check_out, time(18, 0))


class ProgressBarAndPropagationTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(email='pb_a@example.com', full_name='PB A', password='StrongPass!234')
        self.user_b = User.objects.create_user(email='pb_b@example.com', full_name='PB B', password='StrongPass!234')
        self.settings_a = AttendanceSettings.get_for_user(self.user_a)
        self.settings_b = AttendanceSettings.get_for_user(self.user_b)
        self.settings_a.daily_working_minutes = 480  # 08h 00m
        self.settings_a.save()
        self.settings_b.daily_working_minutes = 600  # 10h 00m
        self.settings_b.save()
        self.client_a = Client()
        self.client_a.force_login(self.user_a)

    def test_progress_bar_renders_across_all_states(self):
        # 1. Unrecorded working date (initial state with no Check-in): Green 00:00, Red full target (08:00), 0%
        res_unrec = self.client_a.get(reverse('entry_date', kwargs={'date_str': '2026-11-18'}))
        self.assertContains(res_unrec, 'id="dailyProgressSection"')
        self.assertContains(res_unrec, '<span id="progressGreenTime" class="progress-graph-time">00:00</span>', html=True)
        self.assertContains(res_unrec, '<span id="progressRedTime" class="progress-graph-time">08:00</span>', html=True)
        self.assertContains(res_unrec, '<span class="progress-pct" id="dailyProgressHeaderPct">0%</span>', html=True)

        # 2. Incomplete present on past date (00:00 green, full configured 08:00 red, 0%)
        AttendanceRecord.objects.create(
            user=self.user_a, date=date(2026, 11, 17), status='present', check_in=time(9, 0), check_out=None
        )
        res_inc = self.client_a.get(reverse('entry_date', kwargs={'date_str': '2026-11-17'}))
        self.assertContains(res_inc, '<span id="progressGreenTime" class="progress-graph-time">00:00</span>', html=True)
        self.assertContains(res_inc, '<span id="progressRedTime" class="progress-graph-time">08:00</span>', html=True)
        self.assertContains(res_inc, '0%')
        self.assertContains(res_inc, 'Checkout Missing')
        self.assertContains(res_inc, 'alert-close-btn', count=2)

        # 3. Partial progress (04:00 out of 08:00 = 50%)
        AttendanceRecord.objects.create(
            user=self.user_a, date=date(2026, 11, 16), status='present', check_in=time(9, 0), check_out=time(13, 0)
        )
        res_part = self.client_a.get(reverse('entry_date', kwargs={'date_str': '2026-11-16'}))
        self.assertContains(res_part, '<span id="progressGreenTime" class="progress-graph-time">04:00</span>', html=True)
        self.assertContains(res_part, '<span id="progressRedTime" class="progress-graph-time">04:00</span>', html=True)
        self.assertContains(res_part, '50%')

        # 4. 100% progress (08:00 green, 00:00 red)
        AttendanceRecord.objects.create(
            user=self.user_a, date=date(2026, 11, 13), status='present', check_in=time(9, 0), check_out=time(17, 0)
        )
        res_full = self.client_a.get(reverse('entry_date', kwargs={'date_str': '2026-11-13'}))
        self.assertContains(res_full, '<span id="progressGreenTime" class="progress-graph-time">08:00</span>', html=True)
        self.assertContains(res_full, '<span id="progressRedTime" class="progress-graph-time">00:00</span>', html=True)
        self.assertContains(res_full, '100%')

        # 5. Leave -> Not Applicable
        AttendanceRecord.objects.create(
            user=self.user_a, date=date(2026, 11, 12), status='paid_leave', leave_reason='Trip'
        )
        res_leave = self.client_a.get(reverse('entry_date', kwargs={'date_str': '2026-11-12'}))
        self.assertContains(res_leave, 'id="dailyProgressSection"')
        self.assertContains(res_leave, 'Not Applicable')

        # 6. Validation error POST still renders progress graph
        res_err = self.client_a.post(reverse('entry_date', kwargs={'date_str': '2026-11-11'}), {
            'status': 'present',
            'check_in': '',
            'check_out': '',
        })
        self.assertEqual(res_err.status_code, 200)
        self.assertContains(res_err, 'id="dailyProgressSection"')

        # 7. Off Saturday completed Present shows actual 05:00 HH:MM in green + No Daily Target + Extra Credit preserved
        sat_off = date(2026, 11, 14)
        SaturdaySchedule.objects.create(user=self.user_a, date=sat_off, saturday_type='off')
        AttendanceRecord.objects.create(
            user=self.user_a, date=sat_off, status='present', check_in=time(9, 0), check_out=time(14, 0)
        )
        res_off_sat = self.client_a.get(reverse('entry_date', kwargs={'date_str': '2026-11-14'}))
        self.assertContains(res_off_sat, '<span id="progressGreenTime" class="progress-graph-time">05:00</span>', html=True)
        self.assertContains(res_off_sat, 'No Daily Target')
        self.assertEqual(res_off_sat.context['daily_summary']['extra_minutes'], 300)
        self.assertEqual(res_off_sat.context['daily_summary']['extra_formatted'], '05h 00m')

        # 8. Sunday (Weekly Off) with Present record gets NO Extra Credit and shows Not Applicable
        sunday = date(2026, 11, 15)
        AttendanceRecord.objects.create(
            user=self.user_a, date=sunday, status='present', check_in=time(9, 0), check_out=time(14, 0)
        )
        res_sun = self.client_a.get(reverse('entry_date', kwargs={'date_str': '2026-11-15'}))
        self.assertContains(res_sun, 'Weekly Off')
        self.assertContains(res_sun, 'Not Applicable')
        self.assertEqual(res_sun.context['daily_summary']['extra_minutes'], 0)

        # 9. Not Set Saturday shows Not Applicable
        sat_not_set = date(2026, 11, 21)
        res_not_set = self.client_a.get(reverse('entry_date', kwargs={'date_str': '2026-11-21'}))
        self.assertContains(res_not_set, 'Schedule Not Set')
        self.assertContains(res_not_set, 'Not Applicable')

    def test_user_targets_propagate_across_daily_weekly_monthly_and_analytics(self):
        d = date(2026, 11, 10)  # Tuesday
        rec_a = AttendanceRecord.objects.create(user=self.user_a, date=d, status='present', check_in=time(9, 0), check_out=time(17, 0))  # 480m
        rec_b = AttendanceRecord.objects.create(user=self.user_b, date=d, status='present', check_in=time(9, 0), check_out=time(17, 0))  # 480m

        # Sunday Present record must NOT contribute Extra Credit or balance for user_a
        AttendanceRecord.objects.create(user=self.user_a, date=date(2026, 11, 15), status='present', check_in=time(9, 0), check_out=time(13, 0))

        sum_a = calculate_daily_summary(d, rec_a, self.settings_a)
        sum_b = calculate_daily_summary(d, rec_b, self.settings_b)
        self.assertEqual(sum_a['required_minutes'], 480)
        self.assertEqual(sum_a['progress_pct'], 100)
        self.assertEqual(sum_b['required_minutes'], 600)
        self.assertEqual(sum_b['remaining_minutes'], 120)
        self.assertEqual(sum_b['progress_pct'], 80)

        simulated_now = datetime(2026, 11, 20, 12, 0, tzinfo=TIMEZONE_KOLKATA)
        monthly_a = calculate_monthly_summary(2026, 11, self.user_a, self.settings_a, current_dt=simulated_now)
        monthly_b = calculate_monthly_summary(2026, 11, self.user_b, self.settings_b, current_dt=simulated_now)

        self.assertEqual(monthly_a['total_eligible_days'], 1)
        self.assertEqual(monthly_a['total_actual_worked_minutes'], 480)
        self.assertEqual(monthly_a['total_monthly_target_minutes'], 480)
        self.assertEqual(monthly_a['monthly_balance_minutes'], 0)
        self.assertEqual(monthly_a['remaining_eligible_days'], 0)
        self.assertEqual(monthly_a['monthly_avg_target_formatted'], '08h 00m')
        self.assertTrue(monthly_a['is_monthly_target_achieved'])

        # Weekly summary reflects 8h target for user_a
        week_2_a = [w for w in monthly_a['weekly_summaries'] if w['eligible_days'] == 1][0]
        self.assertEqual(week_2_a['required_minutes'], 480)
        self.assertTrue(week_2_a['is_achieved'])

        self.assertEqual(monthly_b['total_monthly_target_minutes'], 600)
        self.assertEqual(monthly_b['monthly_balance_minutes'], -120)
        self.assertEqual(monthly_b['monthly_avg_target_formatted'], '10h 00m')
        self.assertFalse(monthly_b['is_monthly_target_achieved'])

        res_analytics_a = self.client_a.get(reverse('analytics') + '?year=2026&month=11')
        self.assertEqual(res_analytics_a.context['daily_target_hours'], 8.0)
        self.assertContains(res_analytics_a, 'Target: 08h 00m')
        self.assertContains(res_analytics_a, "data-target-hours='8.0'")
        self.assertContains(res_analytics_a, "data-target-formatted='08h 00m'")
        self.assertNotContains(res_analytics_a, '09h 15m')
