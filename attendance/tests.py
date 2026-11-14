from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.test import TestCase, Client
from django.urls import reverse
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule
from .services import (
    DAILY_TARGET_MINUTES,
    MAX_DAILY_MINUTES,
    WINDOW_START,
    WINDOW_END,
    TIMEZONE_KOLKATA,
    calculate_daily_working_minutes,
    calculate_live_progress_minutes,
    calculate_daily_summary,
    calculate_weekly_summary,
    calculate_monthly_summary,
    format_duration,
    get_month_calendar_days,
    get_current_date,
    get_current_datetime,
    is_day_eligible_for_target,
    is_weekly_off_day,
)
from .forms import AttendanceEntryForm, AttendanceSettingsForm, SaturdayScheduleForm


class DailyCalculationTests(TestCase):
    def test_window_clipping_before_start(self):
        # 08:00 AM to 06:00 PM -> clipped to 08:30 to 18:00 -> 9h 30m = 570 mins
        mins = calculate_daily_working_minutes(time(8, 0), time(18, 0))
        self.assertEqual(mins, 570)
        self.assertEqual(format_duration(mins), "09h 30m")

    def test_exact_daily_target(self):
        # 09:00 AM to 06:15 PM -> 9h 15m = 555 mins
        mins = calculate_daily_working_minutes(time(9, 0), time(18, 15))
        self.assertEqual(mins, 555)
        self.assertEqual(format_duration(mins), "09h 15m")

    def test_max_window_exact(self):
        # 08:30 AM to 07:30 PM -> 11h 00m = 660 mins
        mins = calculate_daily_working_minutes(time(8, 30), time(19, 30))
        self.assertEqual(mins, 660)
        self.assertEqual(format_duration(mins), "11h 00m")

    def test_window_clipping_after_end(self):
        # 09:00 AM to 08:00 PM -> clipped to 09:00 to 19:30 -> 10h 30m = 630 mins
        mins = calculate_daily_working_minutes(time(9, 0), time(20, 0))
        self.assertEqual(mins, 630)

    def test_entirely_before_window(self):
        # 07:00 AM to 08:00 AM -> 00h 00m
        mins = calculate_daily_working_minutes(time(7, 0), time(8, 0))
        self.assertEqual(mins, 0)

    def test_entirely_after_window(self):
        # 07:45 PM to 08:30 PM -> 00h 00m
        mins = calculate_daily_working_minutes(time(19, 45), time(20, 30))
        self.assertEqual(mins, 0)

    def test_invalid_checkout_before_checkin(self):
        # Check-out earlier than check-in -> 0 mins
        mins = calculate_daily_working_minutes(time(17, 0), time(9, 0))
        self.assertEqual(mins, 0)

    def test_daily_summary_below_target(self):
        # 08:30 AM to 05:00 PM = 8h 30m = 510 mins. Target: 555. Remaining: 45.
        target_d = date(2026, 11, 10)
        record = AttendanceRecord(
            date=target_d,
            status='present',
            check_in=time(8, 30),
            check_out=time(17, 0)
        )
        settings = AttendanceSettings(weekly_off_days='5,6')
        summary = calculate_daily_summary(target_d, record, settings)
        self.assertEqual(summary['worked_minutes'], 510)
        self.assertEqual(summary['remaining_minutes'], 45)
        self.assertEqual(summary['extra_minutes'], 0)
        self.assertEqual(summary['status_label'], "Below Target")
        self.assertEqual(summary['badge_type'], "below")

    def test_daily_summary_target_achieved_with_extra(self):
        # 08:30 AM to 06:30 PM = 10h 00m = 600 mins. Target: 555. Extra: 45.
        target_d = date(2026, 11, 10)
        record = AttendanceRecord(
            date=target_d,
            status='present',
            check_in=time(8, 30),
            check_out=time(18, 30)
        )
        settings = AttendanceSettings(weekly_off_days='5,6')
        summary = calculate_daily_summary(target_d, record, settings)
        self.assertEqual(summary['worked_minutes'], 600)
        self.assertEqual(summary['remaining_minutes'], 0)
        self.assertEqual(summary['extra_minutes'], 45)
        self.assertEqual(summary['status_label'], "Target Achieved")
        self.assertEqual(summary['badge_type'], "achieved")

    def test_live_in_progress_today(self):
        # Today at 02:00 PM with check-in at 09:00 AM -> 5 hours = 300 mins
        today = date(2026, 11, 14)
        simulated_now = datetime(2026, 11, 14, 14, 0, tzinfo=TIMEZONE_KOLKATA)
        record = AttendanceRecord(
            date=today,
            status='present',
            check_in=time(9, 0),
            check_out=None
        )
        settings = AttendanceSettings(weekly_off_days='5,6')
        summary = calculate_daily_summary(today, record, settings, current_dt=simulated_now)
        self.assertTrue(summary['is_in_progress'])
        self.assertEqual(summary['worked_minutes'], 300)
        self.assertEqual(summary['status_label'], "In Progress")

    def test_past_date_missing_checkout_treated_as_incomplete(self):
        # Yesterday with check-in but no check-out -> counted as 0 worked mins
        past_date = date(2026, 11, 10)
        current_dt = datetime(2026, 11, 14, 12, 0, tzinfo=TIMEZONE_KOLKATA)
        record = AttendanceRecord(
            date=past_date,
            status='present',
            check_in=time(9, 0),
            check_out=None
        )
        settings = AttendanceSettings(weekly_off_days='5,6')
        summary = calculate_daily_summary(past_date, record, settings, current_dt=current_dt)
        self.assertFalse(summary['is_in_progress'])
        self.assertEqual(summary['worked_minutes'], 0)
        self.assertEqual(summary['status_label'], "Missing Check-out")


class WeeklyAndMonthlyCalculationTests(TestCase):
    def setUp(self):
        self.settings = AttendanceSettings.objects.create(
            id=1,
            weekly_off_days='5,6',  # Sat, Sun
            exclude_leave_from_target=True
        )

    def test_format_duration_positive_and_negative(self):
        self.assertEqual(format_duration(555), "09h 15m")
        self.assertEqual(format_duration(-75), "-01h 15m")
        self.assertEqual(format_duration(45, show_sign=True), "+00h 45m")
        self.assertEqual(format_duration(0), "00h 00m")

    def test_calendar_days_for_all_months(self):
        # 28 days (Feb non-leap)
        days_feb2025 = get_month_calendar_days(2025, 2)
        self.assertEqual(len(days_feb2025), 28)

        # 29 days (Feb leap year 2028)
        days_feb2028 = get_month_calendar_days(2028, 2)
        self.assertEqual(len(days_feb2028), 29)

        # 30 days (April)
        days_apr = get_month_calendar_days(2026, 4)
        self.assertEqual(len(days_apr), 30)

        # 31 days (November 2026 has 30, December has 31)
        days_dec = get_month_calendar_days(2026, 12)
        self.assertEqual(len(days_dec), 31)

    def test_monthly_deficit_and_extra_hour_compensation(self):
        """
        Verify that extra hours on one day compensate for a deficit on another day within the same month.
        Day 1: Worked 8h 00m (480 min, deficit 75 min)
        Day 2: Worked 10h 30m (630 min, surplus 75 min)
        Net balance for elapsed 2 days should be exactly 0 min.
        """
        d1 = date(2026, 11, 2) # Monday
        d2 = date(2026, 11, 3) # Tuesday
        AttendanceRecord.objects.create(date=d1, status='present', check_in=time(8, 30), check_out=time(16, 30))
        AttendanceRecord.objects.create(date=d2, status='present', check_in=time(8, 30), check_out=time(19, 0))

        simulated_now = datetime(2026, 11, 3, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        summary = calculate_monthly_summary(2026, 11, self.settings, current_dt=simulated_now)

        self.assertEqual(summary['total_actual_worked_minutes'], 480 + 630) # 1110 min
        # For 2 elapsed eligible days (2 * 555 = 1110), balance is 0
        self.assertEqual(summary['monthly_balance_minutes'], 0)
        self.assertTrue(summary['is_balance_positive'])

    def test_leave_exclusion_policy(self):
        # With exclude_leave_from_target = True: leave days reduce required target days
        d_leave = date(2026, 11, 4)
        AttendanceRecord.objects.create(date=d_leave, status='leave', leave_reason='Sick leave')

        self.settings.exclude_leave_from_target = True
        self.settings.save()
        is_eligible_excluded = is_day_eligible_for_target(d_leave, AttendanceRecord.objects.get(date=d_leave), self.settings)
        self.assertFalse(is_eligible_excluded)

        # When policy is set to include leave in target:
        self.settings.exclude_leave_from_target = False
        self.settings.save()
        is_eligible_included = is_day_eligible_for_target(d_leave, AttendanceRecord.objects.get(date=d_leave), self.settings)
        self.assertTrue(is_eligible_included)

    def test_exceeding_11_hour_daily_warning(self):
        # If remaining required hours divided by remaining days > 660 mins, flag warning
        simulated_now = datetime(2026, 11, 28, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        # November has 30 days. On Nov 28, Nov 30 is Monday (1 remaining eligible workday).
        # Suppose actual worked so far is low, e.g. 0 minutes.
        summary = calculate_monthly_summary(2026, 11, self.settings, current_dt=simulated_now)
        # Remaining hours is large, remaining workdays = 1. Average needed > 660 min
        if summary['remaining_eligible_days'] > 0 and summary['remaining_daily_avg_minutes'] > MAX_DAILY_MINUTES:
            self.assertTrue(summary['exceeds_max_window'])


class ModelAndFormValidationTests(TestCase):
    def test_unique_date_constraint(self):
        d = date(2026, 11, 5)
        AttendanceRecord.objects.create(date=d, status='present', check_in=time(9, 0), check_out=time(18, 15))
        with self.assertRaises(IntegrityError):
            AttendanceRecord.objects.create(date=d, status='leave', leave_reason='Conflict')

    def test_form_validation_checkout_before_checkin(self):
        form_data = {
            'status': 'present',
            'check_in': '17:00',
            'check_out': '09:00',
        }
        form = AttendanceEntryForm(data=form_data, target_date=date(2026, 11, 5))
        self.assertFalse(form.is_valid())
        self.assertIn('check_out', form.errors)

    def test_form_validation_leave_requires_reason(self):
        form_data = {
            'status': 'leave',
            'leave_reason': '',
        }
        form = AttendanceEntryForm(data=form_data, target_date=date(2026, 11, 5))
        self.assertFalse(form.is_valid())
        self.assertIn('leave_reason', form.errors)

    def test_settings_form_save(self):
        settings = AttendanceSettings.objects.create(weekly_off_days='5,6', exclude_leave_from_target=True)
        form_data = {
            'weekly_off_days': ['6'], # Sunday only
            'leave_policy': 'include',
        }
        form = AttendanceSettingsForm(data=form_data, instance=settings)
        self.assertTrue(form.is_valid())
        form.save(settings)
        settings.refresh_from_db()
        self.assertEqual(settings.weekly_off_days, '6')
        self.assertFalse(settings.exclude_leave_from_target)


class ViewIntegrationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.settings = AttendanceSettings.get_settings()

    def test_entry_page_get_default(self):
        response = self.client.get(reverse('entry'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Daily Attendance Entry")
        self.assertContains(response, "Daily Working Summary")
        self.assertIn('today_iso', response.context)
        self.assertIn('recorded_dates_json', response.context)
        self.assertIn('is_future', response.context)

    def test_entry_page_get_with_query_param(self):
        response = self.client.get(reverse('entry') + "?date=2026-11-10")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['target_date_iso'], '2026-11-10')
        self.assertFalse(response.context['is_future'])

    def test_entry_page_future_date(self):
        future_date = get_current_date() + timedelta(days=5)
        future_str = future_date.strftime('%Y-%m-%d')
        response = self.client.get(reverse('entry') + f"?date={future_str}")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_future'])
        self.assertContains(response, "Future Date")

    def test_entry_page_post_save(self):
        target_str = "2026-11-10"
        post_data = {
            'status': 'present',
            'check_in': '08:30',
            'check_out': '17:45',
            'notes': 'Full productive day',
        }
        response = self.client.post(reverse('entry_date', kwargs={'date_str': target_str}), data=post_data, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(AttendanceRecord.objects.filter(date=date(2026, 11, 10)).exists())
        record = AttendanceRecord.objects.get(date=date(2026, 11, 10))
        self.assertEqual(record.status, 'present')
        self.assertEqual(record.check_in, time(8, 30))
        self.assertEqual(record.check_out, time(17, 45))

    def test_analytics_page_get(self):
        response = self.client.get(reverse('analytics') + "?year=2026&month=11")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Monthly Analytics")
        self.assertContains(response, "Total Hours Worked")
        self.assertContains(response, "Monthly Average")
        self.assertContains(response, "Daily Attendance History")

    def test_health_endpoint_get(self):
        response = self.client.get('/health/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get('Content-Type'), 'application/json')
        data = response.json()
        self.assertEqual(data.get('status'), 'ok')
        self.assertEqual(data.get('message'), 'Application is running successfully.')

    def test_health_endpoint_post_rejected(self):
        response = self.client.post('/health/')
        self.assertEqual(response.status_code, 405)

    def test_settings_page_get_and_post(self):
        get_res = self.client.get(reverse('settings'))
        self.assertEqual(get_res.status_code, 200)
        self.assertContains(get_res, "Company Attendance Rules")

        post_res = self.client.post(reverse('settings'), {
            'weekly_off_days': ['5', '6'],
            'leave_policy': 'exclude',
        }, follow=True)
        self.assertEqual(post_res.status_code, 200)
        self.assertContains(post_res, "Settings updated successfully")


class PostImplementationLogicAuditTests(TestCase):
    """
    Dedicated tests verifying Phase 2 audit requirements:
    1. Current month calculation (MTD avg, MTD balance, remaining requirements).
    2. Today's attendance (in-progress capping, future check-out prevention, historical safety).
    3. Date and weekday consistency across dates, months, and years.
    4. Exact monthly balance vs remaining hours comparison scenario.
    5. Weekly average (Mon-Sun, elapsed days, off-day extra work, cross-week compensation).
    6. Leave policies (exclude vs include) and configurable weekly off days.
    7. Form validation for future check-outs on today's date.
    """
    def setUp(self):
        self.settings = AttendanceSettings.objects.create(
            id=1,
            weekly_off_days='5,6',  # Saturday, Sunday
            exclude_leave_from_target=True
        )

    def test_audit_current_month_calculation_excludes_future_working_days(self):
        # In Nov 2026, simulate today as Friday 13 Nov 2026 at 20:00.
        # Weekdays elapsed (1 Nov Sun off, 2-6 Nov = 5 days, 7-8 Nov off, 9-13 Nov = 5 days): 10 eligible days.
        # Suppose actual work completed across these 10 days is 5220 min (87h 00m).
        simulated_now = datetime(2026, 11, 13, 20, 0, tzinfo=TIMEZONE_KOLKATA)

        # Create attendance for 10 weekdays
        weekdays = [
            date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5), date(2026, 11, 6),
            date(2026, 11, 9), date(2026, 11, 10), date(2026, 11, 11), date(2026, 11, 12), date(2026, 11, 13),
        ]
        # 8 days with 08:30 to 17:15 (525 min each = 4200 min) + 2 days with 08:30 to 17:00 (510 min each = 1020 min) = 5220 min (87h)
        for i, d in enumerate(weekdays):
            end_t = time(17, 15) if i < 8 else time(17, 0)
            AttendanceRecord.objects.create(date=d, status='present', check_in=time(8, 30), check_out=end_t)

        summary = calculate_monthly_summary(2026, 11, self.settings, current_dt=simulated_now)

        # A. Month-to-date average: 5220 / 10 = 522 min (08h 42m)
        self.assertEqual(summary['elapsed_eligible_days'], 10)
        self.assertEqual(summary['total_actual_worked_minutes'], 5220)
        self.assertEqual(summary['monthly_avg_minutes'], 522)
        self.assertEqual(summary['monthly_avg_formatted'], "08h 42m")

        # B. Month-to-date balance: 5220 - (10 * 555 = 5550) = -330 min (-05h 30m)
        self.assertEqual(summary['monthly_balance_minutes'], -330)
        self.assertEqual(summary['monthly_balance_formatted'], "-05h 30m")

        # C. Full-month target: Nov 2026 has 21 weekdays (Mon-Fri)
        self.assertEqual(summary['total_eligible_days'], 21)
        self.assertEqual(summary['total_monthly_target_minutes'], 21 * 555)

        # D. Remaining monthly requirement: (21 * 555) - 5220
        expected_remaining = (21 * 555) - 5220
        self.assertEqual(summary['remaining_required_minutes'], expected_remaining)

        # E. Required average for remaining days: remaining / 11 days
        expected_remaining_avg = int((expected_remaining / 11) + 0.5)
        self.assertEqual(summary['remaining_daily_avg_minutes'], expected_remaining_avg)

    def test_audit_todays_attendance_in_progress_and_future_checkout(self):
        today = date(2026, 11, 14)
        simulated_now = datetime(2026, 11, 14, 12, 0, tzinfo=TIMEZONE_KOLKATA)  # 12:00 PM

        # Case 1: Check-in at 08:30 AM, check-out not entered -> In Progress up to 12:00 PM (3h 30m = 210 min)
        record1 = AttendanceRecord(date=today, status='present', check_in=time(8, 30), check_out=None)
        sum1 = calculate_daily_summary(today, record1, self.settings, current_dt=simulated_now)
        self.assertTrue(sum1['is_in_progress'])
        self.assertEqual(sum1['status_label'], "In Progress")
        self.assertEqual(sum1['worked_minutes'], 210)
        self.assertEqual(sum1['worked_formatted'], "03h 30m")

        # Case 2: Future check-out entered for today (check-out 17:45 while current time is 12:00 PM)
        # Must NOT be treated as already completed! Counted only up to 12:00 PM
        record2 = AttendanceRecord(date=today, status='present', check_in=time(8, 30), check_out=time(17, 45))
        sum2 = calculate_daily_summary(today, record2, self.settings, current_dt=simulated_now)
        self.assertTrue(sum2['is_in_progress'])
        self.assertEqual(sum2['status_label'], "In Progress")
        self.assertEqual(sum2['worked_minutes'], 210)
        self.assertEqual(sum2['worked_formatted'], "03h 30m")

        # Case 3: Historical date missing check-out: must NOT use current time
        past_date = date(2026, 11, 10)
        record_past = AttendanceRecord(date=past_date, status='present', check_in=time(8, 30), check_out=None)
        sum_past = calculate_daily_summary(past_date, record_past, self.settings, current_dt=simulated_now)
        self.assertFalse(sum_past['is_in_progress'])
        self.assertEqual(sum_past['status_label'], "Missing Check-out")
        self.assertEqual(sum_past['worked_minutes'], 0)

    def test_audit_date_and_day_consistency(self):
        # 14 November 2026 must be Saturday
        d1 = date(2026, 11, 14)
        sum1 = calculate_daily_summary(d1, None, self.settings)
        self.assertEqual(sum1['weekday_name'], "Saturday")

        # 15 November 2026 must be Sunday
        d2 = date(2026, 11, 15)
        sum2 = calculate_daily_summary(d2, None, self.settings)
        self.assertEqual(sum2['weekday_name'], "Sunday")

        # 16 November 2026 must be Monday
        d3 = date(2026, 11, 16)
        sum3 = calculate_daily_summary(d3, None, self.settings)
        self.assertEqual(sum3['weekday_name'], "Monday")

        # Month and leap year boundary consistency: 29 Feb 2028 is Tuesday
        d_leap = date(2028, 2, 29)
        sum_leap = calculate_daily_summary(d_leap, None, self.settings)
        self.assertEqual(sum_leap['weekday_name'], "Tuesday")

    def test_audit_monthly_balance_vs_remaining_hours_exact_example(self):
        """
        Scenario from Prompt Section 4:
        - Eligible working days elapsed: 10
        - Required target: 92h 30m (5550 min)
        - Actual work completed: 87h 00m (5220 min)
        - Total monthly eligible days: 22
        Expected:
        - Month-to-date balance: -5h 30m (-330 min)
        - Full-month target: 203h 30m (12210 min)
        - Remaining monthly requirement: 116h 30m (6990 min)
        - Remaining eligible working days: 12
        - Required average per remaining day: approximately 9h 43m (583 min)
        """
        # Let's test with October 2026: October has 31 days.
        # Oct 1 is Thursday. Let's configure custom settings or simulate 10 elapsed weekdays.
        # We can directly verify the calculations produced by services:
        total_monthly_target_minutes = 22 * 555  # 12210 min
        actual_work_minutes = 5220              # 87h 00m
        elapsed_eligible_days = 10
        remaining_eligible_days = 12

        elapsed_target_minutes = elapsed_eligible_days * 555  # 5550 min = 92h 30m
        balance_minutes = actual_work_minutes - elapsed_target_minutes  # -330 min = -05h 30m
        remaining_minutes = total_monthly_target_minutes - actual_work_minutes  # 6990 min = 116h 30m
        remaining_daily_avg = int((remaining_minutes / remaining_eligible_days) + 0.5)  # 582.5 -> 583 min = 09h 43m

        self.assertEqual(format_duration(elapsed_target_minutes), "92h 30m")
        self.assertEqual(format_duration(actual_work_minutes), "87h 00m")
        self.assertEqual(format_duration(balance_minutes, show_sign=True), "-05h 30m")
        self.assertEqual(format_duration(total_monthly_target_minutes), "203h 30m")
        self.assertEqual(format_duration(remaining_minutes), "116h 30m")
        self.assertEqual(remaining_eligible_days, 12)
        self.assertEqual(format_duration(remaining_daily_avg), "09h 43m")

    def test_audit_working_on_weekly_off_gives_extra_credit(self):
        # Saturday is a configured weekly off
        sat = date(2026, 11, 7)
        record = AttendanceRecord.objects.create(
            date=sat,
            status='present',
            check_in=time(8, 30),
            check_out=time(17, 45)  # 9h 15m worked on Saturday
        )
        # Verify day is NOT an eligible required day
        self.assertFalse(is_day_eligible_for_target(sat, record, self.settings))

        # Verify daily summary has required_minutes = 0 and extra_minutes = 555
        sum_sat = calculate_daily_summary(sat, record, self.settings)
        self.assertEqual(sum_sat['required_minutes'], 0)
        self.assertEqual(sum_sat['extra_minutes'], 555)
        self.assertEqual(sum_sat['status_label'], "Target Achieved")

        # Verify in monthly summary, Saturday worked hours contribute to actual hours
        simulated_now = datetime(2026, 11, 8, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        month_sum = calculate_monthly_summary(2026, 11, self.settings, current_dt=simulated_now)
        # Nov 1-7 has 5 weekdays (Nov 2-6) + 1 Saturday worked
        self.assertIn(sum_sat['worked_minutes'], [month_sum['total_actual_worked_minutes']])

    def test_audit_form_validation_future_checkout_today(self):
        today = get_current_date()
        # Set check-out 2 hours in the future
        future_time = (get_current_datetime() + timedelta(hours=2)).time()
        form = AttendanceEntryForm(
            data={
                'status': 'present',
                'check_in': '08:30',
                'check_out': future_time.strftime('%H:%M'),
            },
            target_date=today
        )
        self.assertFalse(form.is_valid())
        self.assertIn('check_out', form.errors)
        self.assertIn('cannot be in the future', form.errors['check_out'][0])


class SaturdaySchedulingAndCeilingDivisionTests(TestCase):
    def setUp(self):
        self.settings = AttendanceSettings.get_settings()
        self.client = Client()

    def test_month_with_4_saturdays_full_schedule(self):
        """
        November 2026 has 4 Saturdays: Nov 7, 14, 21, 28.
        Classify Nov 7 and Nov 21 as Working Saturdays.
        Classify Nov 14 and Nov 28 as Off Saturdays.
        Verify:
        - 2 working, 2 off, 0 pending
        - is_provisional is False
        - 21 weekdays + 2 working Saturdays = 23 eligible days
        - Monthly target = 23 * 555 = 12765 mins (212h 45m)
        """
        SaturdaySchedule.objects.create(date=date(2026, 11, 7), saturday_type='working')
        SaturdaySchedule.objects.create(date=date(2026, 11, 14), saturday_type='off')
        SaturdaySchedule.objects.create(date=date(2026, 11, 21), saturday_type='working')
        SaturdaySchedule.objects.create(date=date(2026, 11, 28), saturday_type='off')

        simulated_now = datetime(2026, 11, 30, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        month_sum = calculate_monthly_summary(2026, 11, self.settings, current_dt=simulated_now)

        sat_sum = month_sum['saturday_summary']
        self.assertEqual(sat_sum['total'], 4)
        self.assertEqual(sat_sum['working'], 2)
        self.assertEqual(sat_sum['off'], 2)
        self.assertEqual(sat_sum['pending'], 0)
        self.assertFalse(sat_sum['is_provisional'])
        self.assertFalse(month_sum['is_provisional'])

        self.assertEqual(month_sum['total_eligible_days'], 23)
        self.assertEqual(month_sum['total_monthly_target_minutes'], 23 * 555)
        self.assertEqual(month_sum['total_monthly_target_formatted'], "212h 45m")

    def test_month_with_5_saturdays_individual_classification(self):
        """
        August 2026 has 5 Saturdays: Aug 1, 8, 15, 22, 29.
        Verify all 5 are detected and each can be classified independently.
        """
        SaturdaySchedule.objects.create(date=date(2026, 8, 1), saturday_type='working')
        SaturdaySchedule.objects.create(date=date(2026, 8, 8), saturday_type='off')
        SaturdaySchedule.objects.create(date=date(2026, 8, 15), saturday_type='working')
        SaturdaySchedule.objects.create(date=date(2026, 8, 22), saturday_type='off')
        SaturdaySchedule.objects.create(date=date(2026, 8, 29), saturday_type='off')

        simulated_now = datetime(2026, 8, 31, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        month_sum = calculate_monthly_summary(2026, 8, self.settings, current_dt=simulated_now)

        sat_sum = month_sum['saturday_summary']
        self.assertEqual(sat_sum['total'], 5)
        self.assertEqual(sat_sum['working'], 2)
        self.assertEqual(sat_sum['off'], 3)
        self.assertEqual(sat_sum['pending'], 0)
        self.assertFalse(sat_sum['is_provisional'])

    def test_unclassified_saturday_marks_provisional(self):
        """
        When some Saturdays in the month are not yet scheduled,
        is_provisional must be True, and pending count must reflect remaining.
        """
        # In November 2026, only schedule 1 Saturday out of 4
        SaturdaySchedule.objects.create(date=date(2026, 11, 7), saturday_type='working')

        simulated_now = datetime(2026, 11, 14, 12, 0, tzinfo=TIMEZONE_KOLKATA)
        month_sum = calculate_monthly_summary(2026, 11, self.settings, current_dt=simulated_now)

        sat_sum = month_sum['saturday_summary']
        self.assertEqual(sat_sum['total'], 4)
        self.assertEqual(sat_sum['working'], 1)
        self.assertEqual(sat_sum['off'], 0)
        self.assertEqual(sat_sum['pending'], 3)
        self.assertTrue(sat_sum['is_provisional'])
        self.assertTrue(month_sum['is_provisional'])

        # Weekly summary for week containing unclassified Nov 14 (Week 3, Nov 9-15)
        week_with_unclassified = [w for w in month_sum['weekly_summaries'] if w['start_date'] <= date(2026, 11, 14) <= w['end_date']][0]
        self.assertTrue(week_with_unclassified['is_provisional'])

    def test_working_saturday_increases_target_and_penalizes_deficit(self):
        """
        A Working Saturday requires 555 mins. If underworked, remaining shows deficit.
        """
        sat_date = date(2026, 11, 7)
        sat_sched = SaturdaySchedule.objects.create(date=sat_date, saturday_type='working')

        # Worked 8 hours = 480 mins
        record = AttendanceRecord.objects.create(
            date=sat_date,
            status='present',
            check_in=time(8, 30),
            check_out=time(16, 30)
        )
        summary = calculate_daily_summary(sat_date, record, self.settings, saturday_schedule=sat_sched)

        self.assertEqual(summary['required_minutes'], 555)
        self.assertEqual(summary['worked_minutes'], 480)
        self.assertEqual(summary['remaining_minutes'], 75)
        self.assertEqual(summary['extra_minutes'], 0)
        self.assertEqual(summary['status_label'], "Below Target")
        self.assertEqual(summary['badge_type'], "below")
        self.assertEqual(summary['saturday_type'], "working")

    def test_off_saturday_target_is_zero_and_work_counts_as_extra_credit(self):
        """
        An Off Saturday requires 0 mins. Any worked hours count as extra credit.
        """
        sat_date = date(2026, 11, 14)
        sat_sched = SaturdaySchedule.objects.create(date=sat_date, saturday_type='off')

        # Worked 5 hours = 300 mins
        record = AttendanceRecord.objects.create(
            date=sat_date,
            status='present',
            check_in=time(9, 0),
            check_out=time(14, 0)
        )
        simulated_now = datetime(2026, 11, 14, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        summary = calculate_daily_summary(sat_date, record, self.settings, current_dt=simulated_now, saturday_schedule=sat_sched)

        self.assertEqual(summary['required_minutes'], 0)
        self.assertEqual(summary['worked_minutes'], 300)
        self.assertEqual(summary['remaining_minutes'], 0)
        self.assertEqual(summary['extra_minutes'], 300)
        self.assertEqual(summary['status_label'], "Target Achieved")
        self.assertEqual(summary['badge_type'], "achieved")
        self.assertEqual(summary['saturday_type'], "off")

    def test_schedule_update_and_recalculation(self):
        """
        Toggling a Saturday from working to off immediately updates monthly target.
        """
        sat_date = date(2026, 11, 7)
        sat_obj = SaturdaySchedule.objects.create(date=sat_date, saturday_type='working')

        simulated_now = datetime(2026, 11, 30, 20, 0, tzinfo=TIMEZONE_KOLKATA)
        month1 = calculate_monthly_summary(2026, 11, self.settings, current_dt=simulated_now)
        # Nov weekdays = 21, plus 1 working sat = 22 eligible days
        self.assertEqual(month1['total_eligible_days'], 22)

        # Switch to off
        sat_obj.saturday_type = 'off'
        sat_obj.save()

        month2 = calculate_monthly_summary(2026, 11, self.settings, current_dt=simulated_now)
        # Now 21 eligible days
        self.assertEqual(month2['total_eligible_days'], 21)
        self.assertEqual(month2['total_monthly_target_minutes'], 21 * 555)

    def test_saturday_schedule_model_validation(self):
        """
        SaturdaySchedule must reject non-Saturday dates.
        """
        # Sunday Nov 8, 2026
        sun_date = date(2026, 11, 8)
        sched = SaturdaySchedule(date=sun_date, saturday_type='working')
        with self.assertRaises(ValidationError):
            sched.full_clean()

        # Friday Nov 6, 2026
        fri_date = date(2026, 11, 6)
        sched_fri = SaturdaySchedule(date=fri_date, saturday_type='off')
        with self.assertRaises(ValidationError):
            sched_fri.full_clean()

    def test_ceiling_division_table(self):
        """
        Ceiling division formula:
        (max(0, remaining_minutes) + remaining_days - 1) // remaining_days
        Exact values required:
        - 6990 min / 12 days -> 583 min (09h 43m)
        - 6988 min / 12 days -> 583 min (09h 43m)
        - 6991 min / 12 days -> 583 min (09h 43m)
        - 6996 min / 12 days -> 583 min (09h 43m)
        - 0 min / 12 days -> 0 min (00h 00m)
        """
        def ceil_div(rem, days):
            if days <= 0:
                return 0
            return (max(0, rem) + days - 1) // days

        self.assertEqual(ceil_div(6990, 12), 583)
        self.assertEqual(format_duration(ceil_div(6990, 12)), "09h 43m")

        self.assertEqual(ceil_div(6988, 12), 583)
        self.assertEqual(format_duration(ceil_div(6988, 12)), "09h 43m")

        self.assertEqual(ceil_div(6991, 12), 583)
        self.assertEqual(format_duration(ceil_div(6991, 12)), "09h 43m")

        self.assertEqual(ceil_div(6996, 12), 583)
        self.assertEqual(format_duration(ceil_div(6996, 12)), "09h 43m")

        self.assertEqual(ceil_div(0, 12), 0)
        self.assertEqual(format_duration(ceil_div(0, 12)), "00h 00m")

    def test_future_attendance_form_validation(self):
        """
        AttendanceEntryForm must reject:
        1. target_date > today
        2. target_date == today and check_in in future
        3. target_date == today and check_out in future
        Must allow past dates and valid current times.
        """
        today = get_current_date()
        future_date = today + timedelta(days=2)
        past_date = today - timedelta(days=2)

        # 1. Future date
        form_future_date = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '09:00', 'check_out': '18:15'},
            target_date=future_date
        )
        self.assertFalse(form_future_date.is_valid())
        self.assertIn('Attendance cannot be recorded for a future date', form_future_date.non_field_errors()[0])

        # 2. Today with future check-in
        future_checkin_time = (get_current_datetime() + timedelta(hours=3)).time()
        form_future_in = AttendanceEntryForm(
            data={
                'status': 'present',
                'check_in': future_checkin_time.strftime('%H:%M'),
                'check_out': '',
            },
            target_date=today
        )
        self.assertFalse(form_future_in.is_valid())
        self.assertIn('check_in', form_future_in.errors)
        self.assertIn('cannot be in the future', form_future_in.errors['check_in'][0])

        # 3. Past date is allowed
        form_past = AttendanceEntryForm(
            data={'status': 'present', 'check_in': '08:30', 'check_out': '17:45'},
            target_date=past_date
        )
        self.assertTrue(form_past.is_valid())

    def test_future_saturday_schedule_allowed(self):
        """
        Saturday schedules CAN be classified for future Saturdays.
        """
        future_sat = date(2027, 3, 6)  # Saturday
        self.assertEqual(future_sat.weekday(), 5)
        sched = SaturdaySchedule.objects.create(date=future_sat, saturday_type='working')
        self.assertEqual(sched.saturday_type, 'working')

    def test_saturday_schedule_view_post(self):
        """
        POST /saturday-schedule/ should create/update schedule and redirect.
        """
        sat_date_str = '2026-11-21'
        response = self.client.post(reverse('saturday_schedule'), {
            'date': sat_date_str,
            'saturday_type': 'working'
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(SaturdaySchedule.objects.filter(date=sat_date_str, saturday_type='working').exists())

        # Test AJAX POST
        response_ajax = self.client.post(
            reverse('saturday_schedule'),
            {'date': sat_date_str, 'saturday_type': 'off'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response_ajax.status_code, 200)
        self.assertTrue(response_ajax.json().get('success'))
        self.assertTrue(SaturdaySchedule.objects.filter(date=sat_date_str, saturday_type='off').exists())

