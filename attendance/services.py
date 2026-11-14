import calendar
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.utils import timezone

from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule

# Constants
DAILY_TARGET_MINUTES = 555  # 9 hours 15 minutes
MAX_DAILY_MINUTES = 660     # 11 hours (08:30 AM to 07:30 PM)

WINDOW_START = time(8, 30)  # 08:30 AM
WINDOW_END = time(19, 30)   # 07:30 PM

TIMEZONE_KOLKATA = ZoneInfo("Asia/Kolkata")


def get_current_datetime():
    """Returns the current datetime in Asia/Kolkata timezone."""
    return datetime.now(TIMEZONE_KOLKATA)


def get_current_date():
    """Returns today's date in Asia/Kolkata timezone."""
    return get_current_datetime().date()


def format_duration(minutes, show_sign=False):
    """
    Format integer minutes into string format like '09h 15m' or '-05h 30m' or '+02h 15m'.
    """
    if minutes is None:
        return "00h 00m"

    is_negative = minutes < 0
    abs_mins = abs(int(minutes))
    hours = abs_mins // 60
    mins = abs_mins % 60

    sign_str = ""
    if is_negative:
        sign_str = "-"
    elif show_sign and abs_mins > 0:
        sign_str = "+"

    return f"{sign_str}{hours:02d}h {mins:02d}m"


def clip_time_to_window(t):
    """Clips a time object to the 08:30 AM - 07:30 PM window."""
    if t < WINDOW_START:
        return WINDOW_START
    if t > WINDOW_END:
        return WINDOW_END
    return t


def calculate_daily_working_minutes(check_in, check_out):
    """
    Calculates worked minutes between check_in and check_out clipped to 08:30 AM - 07:30 PM.
    Returns 0 if check_out <= check_in or out of window.
    """
    if not check_in or not check_out:
        return 0

    if check_out <= check_in:
        return 0

    # If completely outside window
    if check_in >= WINDOW_END or check_out <= WINDOW_START:
        return 0

    effective_in = clip_time_to_window(check_in)
    effective_out = clip_time_to_window(check_out)

    if effective_out <= effective_in:
        return 0

    # Combine with a dummy date to compute total minutes cleanly
    dummy_date = date(2000, 1, 1)
    dt_in = datetime.combine(dummy_date, effective_in)
    dt_out = datetime.combine(dummy_date, effective_out)

    diff_seconds = (dt_out - dt_in).total_seconds()
    minutes = max(0, int(diff_seconds // 60))
    return min(minutes, MAX_DAILY_MINUTES)


def calculate_live_progress_minutes(check_in, current_dt=None):
    """
    For today's in-progress attendance when check_out is not yet recorded.
    Uses current time clipped to 07:30 PM.
    """
    if not check_in:
        return 0

    if current_dt is None:
        current_dt = get_current_datetime()

    current_t = current_dt.time()

    # If current time is earlier than check_in or earlier than window start
    if current_t <= check_in or current_t <= WINDOW_START:
        return 0

    effective_in = clip_time_to_window(check_in)
    effective_out = clip_time_to_window(min(current_t, WINDOW_END))

    if effective_out <= effective_in:
        return 0

    dummy_date = date(2000, 1, 1)
    dt_in = datetime.combine(dummy_date, effective_in)
    dt_out = datetime.combine(dummy_date, effective_out)

    diff_seconds = (dt_out - dt_in).total_seconds()
    minutes = max(0, int(diff_seconds // 60))
    return min(minutes, MAX_DAILY_MINUTES)


def is_weekly_off_day(target_date, settings, saturday_schedule=None):
    """
    Checks if target_date is a weekly off day.
    For Saturday (weekday == 5):
      - Determined exclusively by its SaturdaySchedule:
        'off' -> True
        'working' -> False
        None / 'not_set' -> False (pending classification)
      - The old global settings.weekly_off_days does NOT override per-date SaturdaySchedule.
    For non-Saturdays:
      - Checks settings.get_weekly_off_set() excluding 5 (Saturday).
    """
    if target_date.weekday() == 5:
        if saturday_schedule is None:
            saturday_schedule = SaturdaySchedule.objects.filter(date=target_date).first()
        if saturday_schedule and saturday_schedule.saturday_type == 'off':
            return True
        return False

    off_set = {x for x in settings.get_weekly_off_set() if x != 5}
    return target_date.weekday() in off_set


def calculate_daily_summary(target_date, record=None, settings=None, current_dt=None, saturday_schedule=None):
    """
    Calculates detailed daily metrics for a given date.
    Returns a dictionary with all relevant fields.
    """
    if settings is None:
        settings = AttendanceSettings.get_settings()

    if current_dt is None:
        current_dt = get_current_datetime()

    today = current_dt.date()
    is_today = (target_date == today)
    is_past = (target_date < today)
    is_future = (target_date > today)

    is_saturday = (target_date.weekday() == 5)
    saturday_type = None
    saturday_label = None

    if is_saturday:
        if saturday_schedule is None:
            saturday_schedule = SaturdaySchedule.objects.filter(date=target_date).first()
        if saturday_schedule:
            saturday_type = saturday_schedule.saturday_type
            saturday_label = saturday_schedule.get_saturday_type_display()
        else:
            saturday_type = 'not_set'
            saturday_label = 'Schedule Not Set'

    is_configured_weekly_off = is_weekly_off_day(target_date, settings, saturday_schedule)

    # Defaults
    worked_minutes = 0
    is_in_progress = False
    status_label = "Not Entered"
    badge_type = "missing"  # 'achieved', 'below', 'progress', 'leave', 'weekly_off', 'missing', 'upcoming', 'not_set'
    leave_reason = ""
    notes = ""
    check_in = None
    check_out = None

    if record:
        check_in = record.check_in
        check_out = record.check_out
        leave_reason = record.leave_reason
        notes = record.notes

        if record.status == 'weekly_off':
            status_label = "Weekly Off"
            badge_type = "weekly_off"
        elif record.status == 'leave':
            status_label = "Leave"
            badge_type = "leave"
        elif record.status == 'present':
            if check_in:
                # If today and check-out is missing OR in the future, count only up to current time
                if is_today and (not check_out or check_out > current_dt.time()):
                    worked_minutes = calculate_live_progress_minutes(check_in, current_dt)
                    is_in_progress = True
                    status_label = "In Progress"
                    badge_type = "progress"
                elif check_out:
                    worked_minutes = calculate_daily_working_minutes(check_in, check_out)
                    if is_saturday and saturday_type == 'off':
                        status_label = "Target Achieved"
                        badge_type = "achieved"
                    elif worked_minutes >= DAILY_TARGET_MINUTES:
                        status_label = "Target Achieved"
                        badge_type = "achieved"
                    else:
                        status_label = "Below Target"
                        badge_type = "below"
                else:
                    status_label = "Missing Check-out"
                    badge_type = "missing"
            else:
                status_label = "Incomplete Entry"
                badge_type = "missing"
    else:
        # No saved record for this date
        if is_saturday and saturday_type == 'not_set':
            status_label = "Schedule Not Set"
            badge_type = "not_set"
        elif is_saturday and saturday_type == 'off':
            status_label = "Off Saturday"
            badge_type = "weekly_off"
        elif is_configured_weekly_off:
            status_label = "Weekly Off"
            badge_type = "weekly_off"
        elif is_past:
            status_label = "Missing Entry"
            badge_type = "missing"
        elif is_today:
            status_label = "Not Entered"
            badge_type = "missing"
        else:
            status_label = "Upcoming"
            badge_type = "upcoming"

    # Daily target calculation
    if is_saturday:
        if saturday_type == 'working':
            required_minutes = DAILY_TARGET_MINUTES
            if badge_type in ('leave', 'weekly_off'):
                required_minutes = 0
                remaining_minutes = 0
                extra_minutes = 0
            else:
                if worked_minutes >= required_minutes:
                    remaining_minutes = 0
                    extra_minutes = worked_minutes - required_minutes
                else:
                    remaining_minutes = required_minutes - worked_minutes
                    extra_minutes = 0
        elif saturday_type == 'off':
            required_minutes = 0
            remaining_minutes = 0
            extra_minutes = worked_minutes
            if not is_in_progress and worked_minutes > 0:
                status_label = "Target Achieved"
                badge_type = "achieved"
        else:
            # saturday_type == 'not_set'
            required_minutes = 0
            remaining_minutes = 0
            extra_minutes = worked_minutes
    elif badge_type in ('leave', 'weekly_off') or (is_configured_weekly_off and (not record or record.status != 'present')):
        # For leave and weekly off, daily required hours are zero
        required_minutes = 0
        remaining_minutes = 0
        extra_minutes = 0
    elif is_configured_weekly_off and record and record.status == 'present':
        # Working on a weekly off day: required target is 0, all worked hours are extra credit
        required_minutes = 0
        remaining_minutes = 0
        extra_minutes = worked_minutes
        if not is_in_progress and worked_minutes > 0:
            status_label = "Target Achieved"
            badge_type = "achieved"
    else:
        required_minutes = DAILY_TARGET_MINUTES
        if worked_minutes >= required_minutes:
            remaining_minutes = 0
            extra_minutes = worked_minutes - required_minutes
        else:
            remaining_minutes = required_minutes - worked_minutes
            extra_minutes = 0

    progress_pct = 0
    if required_minutes > 0:
        progress_pct = min(100, round((worked_minutes / required_minutes) * 100))
    elif worked_minutes > 0:
        progress_pct = 100

    return {
        'date': target_date,
        'weekday_name': target_date.strftime('%A'),
        'is_today': is_today,
        'is_past': is_past,
        'is_future': is_future,
        'is_saturday': is_saturday,
        'saturday_type': saturday_type,
        'saturday_label': saturday_label,
        'is_in_progress': is_in_progress,
        'status_label': status_label,
        'badge_type': badge_type,
        'record': record,
        'check_in': check_in,
        'check_out': check_out,
        'leave_reason': leave_reason,
        'notes': notes,
        'worked_minutes': worked_minutes,
        'worked_formatted': format_duration(worked_minutes),
        'required_minutes': required_minutes,
        'required_formatted': format_duration(required_minutes),
        'remaining_minutes': remaining_minutes,
        'remaining_formatted': format_duration(remaining_minutes),
        'extra_minutes': extra_minutes,
        'extra_formatted': format_duration(extra_minutes),
        'progress_pct': progress_pct,
    }


def is_day_eligible_for_target(d, record, settings, saturday_schedule=None):
    """
    Determines if a day is an eligible working day for target calculations.
    Returns True if eligible, False otherwise.
    """
    # 1. Saturday handling
    if d.weekday() == 5:
        if saturday_schedule is None:
            saturday_schedule = SaturdaySchedule.objects.filter(date=d).first()
        
        # If Saturday is not classified or is Off, it is NOT an eligible working day
        if not saturday_schedule or saturday_schedule.saturday_type != 'working':
            return False
        
        # If Saturday is classified as Working:
        if record and record.status == 'leave':
            if settings.exclude_leave_from_target:
                return False
            return True
        if record and record.status == 'weekly_off':
            return False
        return True

    # 2. Non-Saturday handling
    if record and record.status == 'weekly_off':
        return False
    if is_weekly_off_day(d, settings, saturday_schedule):
        return False

    # 3. Leave check
    if record and record.status == 'leave':
        if settings.exclude_leave_from_target:
            return False
        return True

    return True

    return True


def get_month_calendar_days(year, month):
    """Returns a list of all date objects for the specified year and month."""
    num_days = calendar.monthrange(year, month)[1]
    return [date(year, month, day) for day in range(1, num_days + 1)]


def calculate_weekly_summary(start_date, end_date, records_by_date, settings, current_dt=None, saturday_schedules_dict=None):
    """
    Calculates weekly average working hours for a given week range (Mon to Sun).
    For the current week, only includes days elapsed so far.
    """
    if current_dt is None:
        current_dt = get_current_datetime()
    today = current_dt.date()

    if saturday_schedules_dict is None:
        sats = SaturdaySchedule.objects.filter(date__range=(start_date, end_date))
        saturday_schedules_dict = {s.date: s for s in sats}

    curr = start_date
    week_dates = []
    while curr <= end_date:
        week_dates.append(curr)
        curr += timedelta(days=1)

    total_worked_minutes = 0
    eligible_days_count = 0
    days_data = []
    has_unclassified_saturday = False

    for d in week_dates:
        record = records_by_date.get(d)
        sat_sched = saturday_schedules_dict.get(d)
        if d.weekday() == 5:
            if not sat_sched or sat_sched.saturday_type not in ('working', 'off'):
                has_unclassified_saturday = True

        is_eligible = is_day_eligible_for_target(d, record, settings, sat_sched)
        is_elapsed = (d <= today)

        day_summary = calculate_daily_summary(d, record, settings, current_dt, sat_sched)
        days_data.append(day_summary)

        # For weekly average:
        # If current week (week contains today or is in future): only count elapsed eligible days
        # If fully completed past week: count all eligible days in that week
        is_completed_week = (end_date < today)
        if is_eligible:
            if is_completed_week or is_elapsed:
                eligible_days_count += 1
        # Actual worked hours on all elapsed days (including weekend/off-day extra work)
        if is_completed_week or is_elapsed:
            total_worked_minutes += day_summary['worked_minutes']

    required_weekly_minutes = eligible_days_count * DAILY_TARGET_MINUTES

    if eligible_days_count > 0:
        avg_minutes = int(round(total_worked_minutes / eligible_days_count))
    else:
        avg_minutes = 0

    balance_minutes = total_worked_minutes - required_weekly_minutes
    is_achieved = (avg_minutes >= DAILY_TARGET_MINUTES) if eligible_days_count > 0 else False

    status_label = "Weekly Target Achieved" if is_achieved else "Weekly Target Below Average"
    if eligible_days_count == 0:
        status_label = "No Working Days"

    return {
        'start_date': start_date,
        'end_date': end_date,
        'label': f"{start_date.strftime('%d %b')} - {end_date.strftime('%d %b')}",
        'eligible_days': eligible_days_count,
        'total_worked_minutes': total_worked_minutes,
        'total_worked_formatted': format_duration(total_worked_minutes),
        'required_minutes': required_weekly_minutes,
        'required_formatted': format_duration(required_weekly_minutes),
        'average_minutes': avg_minutes,
        'average_formatted': format_duration(avg_minutes),
        'balance_minutes': balance_minutes,
        'balance_formatted': format_duration(balance_minutes, show_sign=True),
        'is_achieved': is_achieved,
        'is_provisional': has_unclassified_saturday,
        'status_label': status_label,
        'days_data': days_data,
    }


def calculate_monthly_summary(year, month, settings=None, current_dt=None):
    """
    Computes complete monthly overview and analytics for the specified month and year.
    Handles current vs historical months, remaining requirements, weekly splits, and chart data.
    """
    if settings is None:
        settings = AttendanceSettings.get_settings()

    if current_dt is None:
        current_dt = get_current_datetime()
    today = current_dt.date()

    month_days = get_month_calendar_days(year, month)
    start_date = month_days[0]
    end_date = month_days[-1]

    # Fetch all records and Saturday schedules in this month
    records = AttendanceRecord.objects.filter(date__range=(start_date, end_date))
    records_by_date = {r.date: r for r in records}

    saturday_schedules = SaturdaySchedule.objects.filter(date__range=(start_date, end_date))
    saturday_schedules_dict = {s.date: s for s in saturday_schedules}

    # Saturday stats
    month_saturdays = [d for d in month_days if d.weekday() == 5]
    total_saturdays_count = len(month_saturdays)
    working_saturdays_count = sum(1 for d in month_saturdays if saturday_schedules_dict.get(d) and saturday_schedules_dict[d].saturday_type == 'working')
    off_saturdays_count = sum(1 for d in month_saturdays if saturday_schedules_dict.get(d) and saturday_schedules_dict[d].saturday_type == 'off')
    pending_saturdays_count = sum(1 for d in month_saturdays if not saturday_schedules_dict.get(d) or saturday_schedules_dict[d].saturday_type not in ('working', 'off'))
    has_unclassified_saturdays = (pending_saturdays_count > 0)

    is_current_month = (year == today.year and month == today.month)
    is_past_month = (date(year, month, end_date.day) < today.replace(day=1))
    is_future_month = (date(year, month, 1) > today)

    # 1. Inspect daily data & identify eligible days
    daily_summaries = []
    total_eligible_days = 0
    elapsed_eligible_days = 0
    remaining_eligible_days = 0
    total_actual_worked_minutes = 0

    leave_records = []
    weekly_off_dates = []

    for d in month_days:
        record = records_by_date.get(d)
        sat_sched = saturday_schedules_dict.get(d)
        is_eligible = is_day_eligible_for_target(d, record, settings, sat_sched)
        day_sum = calculate_daily_summary(d, record, settings, current_dt, sat_sched)
        daily_summaries.append(day_sum)

        if record and record.status == 'leave':
            leave_records.append({
                'date': d,
                'reason': record.leave_reason or 'No reason provided',
            })

        if day_sum['badge_type'] == 'weekly_off':
            weekly_off_dates.append(d)

        if is_eligible:
            total_eligible_days += 1
            if d <= today:
                elapsed_eligible_days += 1
                total_actual_worked_minutes += day_sum['worked_minutes']
            else:
                remaining_eligible_days += 1
        else:
            # Non-eligible day (e.g. weekly off, off Saturday, or excluded leave)
            # If user worked on an off day, those minutes count towards actual worked hours
            if d <= today and day_sum['worked_minutes'] > 0:
                total_actual_worked_minutes += day_sum['worked_minutes']

    # Total planned monthly target
    total_monthly_target_minutes = total_eligible_days * DAILY_TARGET_MINUTES

    # Target for elapsed period
    if is_past_month:
        elapsed_target_minutes = total_monthly_target_minutes
        effective_days_for_avg = total_eligible_days
    elif is_current_month:
        elapsed_target_minutes = elapsed_eligible_days * DAILY_TARGET_MINUTES
        effective_days_for_avg = elapsed_eligible_days
    else:
        # Future month
        elapsed_target_minutes = 0
        effective_days_for_avg = 0

    # Monthly Average
    if effective_days_for_avg > 0:
        monthly_avg_minutes = int(round(total_actual_worked_minutes / effective_days_for_avg))
    else:
        monthly_avg_minutes = 0

    # Monthly Balance = Actual Worked - Required Target for elapsed period
    monthly_balance_minutes = total_actual_worked_minutes - elapsed_target_minutes

    # Remaining hours calculation with Ceiling Division
    target_not_achievable = False
    if is_past_month:
        remaining_required_minutes = 0
        remaining_daily_avg_minutes = 0
        exceeds_max_window = False
    elif is_future_month:
        remaining_required_minutes = total_monthly_target_minutes
        if remaining_eligible_days <= 0:
            remaining_daily_avg_minutes = 0 if remaining_required_minutes == 0 else None
            target_not_achievable = (remaining_required_minutes > 0)
        else:
            remaining_daily_avg_minutes = (
                max(0, remaining_required_minutes) + remaining_eligible_days - 1
            ) // remaining_eligible_days
        exceeds_max_window = bool(remaining_daily_avg_minutes and remaining_daily_avg_minutes > MAX_DAILY_MINUTES)
    else:
        # Current month
        remaining_required_minutes = max(0, total_monthly_target_minutes - total_actual_worked_minutes)
        if remaining_eligible_days <= 0:
            remaining_daily_avg_minutes = 0 if remaining_required_minutes == 0 else None
            target_not_achievable = (remaining_required_minutes > 0)
        else:
            remaining_daily_avg_minutes = (
                max(0, remaining_required_minutes) + remaining_eligible_days - 1
            ) // remaining_eligible_days
        exceeds_max_window = bool(remaining_daily_avg_minutes and remaining_daily_avg_minutes > MAX_DAILY_MINUTES)

    remaining_daily_avg_formatted = (
        "Not Achievable" if remaining_daily_avg_minutes is None
        else format_duration(remaining_daily_avg_minutes)
    )

    # Monthly progress percentage
    if total_monthly_target_minutes > 0:
        monthly_progress_pct = min(100, round((total_actual_worked_minutes / total_monthly_target_minutes) * 100))
    else:
        monthly_progress_pct = 100

    # 2. Weekly Summaries
    # Partition month into calendar weeks (Monday to Sunday)
    weekly_summaries = []
    week_num = 1
    # Find Monday of first week
    first_day = month_days[0]
    curr_week_start = first_day
    while curr_week_start <= end_date:
        # Find Sunday of this week or end of month, whichever comes first
        days_until_sunday = 6 - curr_week_start.weekday()
        curr_week_end = min(end_date, curr_week_start + timedelta(days=days_until_sunday))

        week_sum = calculate_weekly_summary(
            curr_week_start, curr_week_end, records_by_date, settings, current_dt, saturday_schedules_dict
        )
        week_sum['week_number'] = week_num
        week_sum['week_title'] = f"Week {week_num}"
        weekly_summaries.append(week_sum)

        week_num += 1
        curr_week_start = curr_week_end + timedelta(days=1)

    # 3. Calendar Grid for Monthly Calendar view
    calendar_grid = []
    month_cal = calendar.monthcalendar(year, month)  # weeks of 7 day integers
    daily_dict = {ds['date'].day: ds for ds in daily_summaries}
    for week in month_cal:
        week_days = []
        for day_num in week:
            if day_num == 0:
                week_days.append(None)
            else:
                week_days.append(daily_dict[day_num])
        calendar_grid.append(week_days)

    # 4. Chart Payload Generation
    # Daily chart data: dates, worked hours (float in hours for Chart.js), target line (9.25)
    daily_chart_labels = []
    daily_chart_values = []
    daily_chart_colors = []
    for ds in daily_summaries:
        daily_chart_labels.append(ds['date'].strftime('%d %b'))
        hours_val = round(ds['worked_minutes'] / 60.0, 2)
        daily_chart_values.append(hours_val)

        if ds['badge_type'] == 'achieved':
            daily_chart_colors.append('#22c55e')  # Green
        elif ds['badge_type'] == 'below':
            daily_chart_colors.append('#ef4444')  # Red
        elif ds['badge_type'] == 'progress':
            daily_chart_colors.append('#f59e0b')  # Amber
        elif ds['badge_type'] == 'leave':
            daily_chart_colors.append('#3b82f6')  # Blue
        elif ds['badge_type'] == 'weekly_off':
            daily_chart_colors.append('#9ca3af')  # Grey
        elif ds['badge_type'] == 'not_set':
            daily_chart_colors.append('#f59e0b')  # Amber for unclassified Saturday
        elif ds['badge_type'] == 'missing':
            daily_chart_colors.append('#f87171')  # Light Red / missing
        else:
            daily_chart_colors.append('#e5e7eb')  # Upcoming grey

    # Weekly chart data
    weekly_chart_labels = [w['week_title'] for w in weekly_summaries]
    weekly_chart_values = [round(w['average_minutes'] / 60.0, 2) for w in weekly_summaries]
    weekly_chart_colors = ['#22c55e' if w['is_achieved'] else '#ef4444' for w in weekly_summaries]

    month_name = calendar.month_name[month]
    target_hours_formatted = format_duration(DAILY_TARGET_MINUTES)

    return {
        'year': year,
        'month': month,
        'month_name': month_name,
        'is_current_month': is_current_month,
        'is_past_month': is_past_month,
        'is_future_month': is_future_month,

        # 6 Overview Cards
        'total_actual_worked_minutes': total_actual_worked_minutes,
        'total_actual_worked_formatted': format_duration(total_actual_worked_minutes),

        'total_monthly_target_minutes': total_monthly_target_minutes,
        'total_monthly_target_formatted': format_duration(total_monthly_target_minutes),

        'monthly_avg_minutes': monthly_avg_minutes,
        'monthly_avg_formatted': format_duration(monthly_avg_minutes),
        'monthly_avg_target_formatted': target_hours_formatted,
        'is_monthly_target_achieved': monthly_avg_minutes >= DAILY_TARGET_MINUTES if effective_days_for_avg > 0 else False,

        'monthly_balance_minutes': monthly_balance_minutes,
        'monthly_balance_formatted': format_duration(monthly_balance_minutes, show_sign=True),
        'is_balance_positive': monthly_balance_minutes >= 0,

        'remaining_required_minutes': remaining_required_minutes,
        'remaining_required_formatted': format_duration(remaining_required_minutes),
        'remaining_eligible_days': remaining_eligible_days,

        'remaining_daily_avg_minutes': remaining_daily_avg_minutes,
        'remaining_daily_avg_formatted': remaining_daily_avg_formatted,
        'exceeds_max_window': exceeds_max_window,
        'target_not_achievable': target_not_achievable,

        # Saturday Scheduling Summary
        'saturday_summary': {
            'total': total_saturdays_count,
            'working': working_saturdays_count,
            'off': off_saturdays_count,
            'pending': pending_saturdays_count,
            'is_provisional': has_unclassified_saturdays,
        },
        'calendar_grid': calendar_grid,
        'is_provisional': has_unclassified_saturdays,

        # Days breakdown
        'total_days_in_month': len(month_days),
        'total_eligible_days': total_eligible_days,
        'elapsed_eligible_days': elapsed_eligible_days,
        'monthly_progress_pct': monthly_progress_pct,

        # Subsections
        'daily_summaries': daily_summaries,
        'weekly_summaries': weekly_summaries,
        'leave_records': leave_records,
        'total_leave_days': len(leave_records),
        'total_weekly_off_days': len(weekly_off_dates),

        # Chart payloads (JSON-serializable)
        'daily_chart_labels': daily_chart_labels,
        'daily_chart_values': daily_chart_values,
        'daily_chart_colors': daily_chart_colors,
        'weekly_chart_labels': weekly_chart_labels,
        'weekly_chart_values': weekly_chart_values,
        'weekly_chart_colors': weekly_chart_colors,
    }

    # Weekly chart data
    weekly_chart_labels = [w['week_title'] for w in weekly_summaries]
    weekly_chart_values = [round(w['average_minutes'] / 60.0, 2) for w in weekly_summaries]
    weekly_chart_colors = ['#22c55e' if w['is_achieved'] else '#ef4444' for w in weekly_summaries]

    month_name = calendar.month_name[month]
    target_hours_formatted = format_duration(DAILY_TARGET_MINUTES)

    return {
        'year': year,
        'month': month,
        'month_name': month_name,
        'is_current_month': is_current_month,
        'is_past_month': is_past_month,
        'is_future_month': is_future_month,

        # 6 Overview Cards
        'total_actual_worked_minutes': total_actual_worked_minutes,
        'total_actual_worked_formatted': format_duration(total_actual_worked_minutes),

        'total_monthly_target_minutes': total_monthly_target_minutes,
        'total_monthly_target_formatted': format_duration(total_monthly_target_minutes),

        'monthly_avg_minutes': monthly_avg_minutes,
        'monthly_avg_formatted': format_duration(monthly_avg_minutes),
        'monthly_avg_target_formatted': target_hours_formatted,
        'is_monthly_target_achieved': monthly_avg_minutes >= DAILY_TARGET_MINUTES if effective_days_for_avg > 0 else False,

        'monthly_balance_minutes': monthly_balance_minutes,
        'monthly_balance_formatted': format_duration(monthly_balance_minutes, show_sign=True),
        'is_balance_positive': monthly_balance_minutes >= 0,

        'remaining_required_minutes': remaining_required_minutes,
        'remaining_required_formatted': format_duration(remaining_required_minutes),
        'remaining_eligible_days': remaining_eligible_days,

        'remaining_daily_avg_minutes': remaining_daily_avg_minutes,
        'remaining_daily_avg_formatted': format_duration(remaining_daily_avg_minutes),
        'exceeds_max_window': exceeds_max_window,

        # Days breakdown
        'total_days_in_month': len(month_days),
        'total_eligible_days': total_eligible_days,
        'elapsed_eligible_days': elapsed_eligible_days,
        'monthly_progress_pct': monthly_progress_pct,

        # Subsections
        'daily_summaries': daily_summaries,
        'weekly_summaries': weekly_summaries,
        'leave_records': leave_records,
        'total_leave_days': len(leave_records),
        'total_weekly_off_days': len(weekly_off_dates),

        # Chart payloads (JSON-serializable)
        'daily_chart_labels': daily_chart_labels,
        'daily_chart_values': daily_chart_values,
        'daily_chart_colors': daily_chart_colors,
        'weekly_chart_labels': weekly_chart_labels,
        'weekly_chart_values': weekly_chart_values,
        'weekly_chart_colors': weekly_chart_colors,
    }
