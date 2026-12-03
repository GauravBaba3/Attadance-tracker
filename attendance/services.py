import calendar
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule

# Constants
DAILY_TARGET_MINUTES = 555  # Default 9 hours 15 minutes
MAX_DAILY_MINUTES = 660     # 11 hours (08:30 AM to 07:30 PM)

WINDOW_START = time(8, 30)  # 08:30 AM
WINDOW_END = time(19, 30)   # 07:30 PM

TIMEZONE_KOLKATA = ZoneInfo("Asia/Kolkata")


def get_user_daily_target_minutes(settings=None):
    """
    Returns the user's configured daily working target in minutes (1..660),
    falling back to DAILY_TARGET_MINUTES (555) only when settings are absent or invalid.
    """
    if settings is not None:
        raw_minutes = getattr(settings, 'daily_working_minutes', None)
        if raw_minutes is not None and not isinstance(raw_minutes, bool):
            try:
                minutes_val = int(raw_minutes)
            except (TypeError, ValueError):
                minutes_val = None
            if minutes_val is not None and 1 <= minutes_val <= MAX_DAILY_MINUTES:
                return minutes_val
    return DAILY_TARGET_MINUTES


def calculate_expected_checkout(check_in, daily_working_minutes):
    """
    Calculates preview-only expected Check-out time as Check-in + configured duration.
    """
    if check_in is None or daily_working_minutes is None:
        return None

    try:
        minutes_val = int(daily_working_minutes)
    except (TypeError, ValueError):
        return None

    if minutes_val < 1:
        return None

    base_dt = datetime.combine(date(2000, 1, 1), check_in)
    expected_dt = base_dt + timedelta(minutes=minutes_val)
    expected_time = expected_dt.time()
    crosses_midnight = expected_dt.date() > base_dt.date()

    return {
        'time': expected_time,
        'time_iso': expected_time.strftime('%H:%M'),
        'time_display': expected_time.strftime('%I:%M %p'),
        'crosses_midnight': crosses_midnight,
        'is_outside_window': False,
        'warning_message': '',
    }

LEAVE_STATUS_LABELS = {
    'company_leave': 'Company Leave',
    'paid_leave': 'Paid Leave',
    'unpaid_leave': 'Unpaid Leave',
}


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


def format_hhmm(minutes):
    """Format non-negative integer minutes strictly as 'HH:MM' (e.g. '04:30')."""
    if minutes is None:
        return "00:00"
    abs_mins = max(0, int(minutes))
    hours = abs_mins // 60
    mins = abs_mins % 60
    return f"{hours:02d}:{mins:02d}"


def clip_time_to_window(t):
    """Clips a time object to the 08:30 AM - 07:30 PM window."""
    if t < WINDOW_START:
        return WINDOW_START
    if t > WINDOW_END:
        return WINDOW_END
    return t


def calculate_daily_working_minutes(check_in, check_out):
    """
    Calculates worked minutes between check_in and check_out (any time of day),
    capped at MAX_DAILY_MINUTES (660).
    Returns 0 if either time is missing or check_out <= check_in.
    """
    if not check_in or not check_out:
        return 0

    if check_out <= check_in:
        return 0

    dummy_date = date(2000, 1, 1)
    dt_in = datetime.combine(dummy_date, check_in)
    dt_out = datetime.combine(dummy_date, check_out)

    diff_seconds = (dt_out - dt_in).total_seconds()
    minutes = max(0, int(diff_seconds // 60))
    return min(minutes, MAX_DAILY_MINUTES)


def is_complete_present_record(record):
    """True only when record is Present with both check_in and check_out in valid order."""
    return bool(
        record
        and record.status == 'present'
        and record.check_in is not None
        and record.check_out is not None
        and record.check_out > record.check_in
    )


def _resolve_saturday_schedule(target_date, settings, saturday_schedule=None):
    if saturday_schedule is not None:
        return saturday_schedule
    user_id = getattr(settings, 'user_id', None)
    if user_id:
        return SaturdaySchedule.objects.filter(user_id=user_id, date=target_date).first()
    return None


def is_weekly_off_day(target_date, settings, saturday_schedule=None):
    """
    Checks if target_date is a weekly off day.
    For Saturday (weekday == 5): determined exclusively by the user's SaturdaySchedule.
    For non-Saturdays: checks settings.get_weekly_off_set() excluding 5 (Saturday).
    """
    if target_date.weekday() == 5:
        sched = _resolve_saturday_schedule(target_date, settings, saturday_schedule)
        return bool(sched and sched.saturday_type == 'off')

    off_set = {x for x in settings.get_weekly_off_set() if x != 5}
    return target_date.weekday() in off_set


def calculate_daily_summary(target_date, record=None, settings=None, current_dt=None, saturday_schedule=None):
    """
    Calculates detailed daily metrics for a given date.
    Only complete Present records contribute worked hours and targets.
    """
    if current_dt is None:
        current_dt = get_current_datetime()

    if settings is None and record is not None and getattr(record, 'user_id', None):
        settings = AttendanceSettings.get_for_user(record.user)

    target_minutes = get_user_daily_target_minutes(settings)
    target_formatted = format_duration(target_minutes)

    today = current_dt.date()
    is_today = (target_date == today)
    is_past = (target_date < today)
    is_future = (target_date > today)

    is_saturday = (target_date.weekday() == 5)
    saturday_type = None
    saturday_label = None

    if is_saturday:
        saturday_schedule = _resolve_saturday_schedule(target_date, settings, saturday_schedule)
        if saturday_schedule:
            saturday_type = saturday_schedule.saturday_type
            saturday_label = saturday_schedule.get_saturday_type_display()
        else:
            saturday_type = 'not_set'
            saturday_label = 'Schedule Not Set'

    is_configured_weekly_off = is_weekly_off_day(target_date, settings, saturday_schedule) if settings else (target_date.weekday() == 6)

    worked_minutes = 0
    required_minutes = 0
    remaining_minutes = 0
    extra_minutes = 0
    status_label = "Not Entered"
    badge_type = "missing"
    leave_reason = ""
    leave_type = None
    notes = ""
    check_in = None
    check_out = None
    missing_time_type = None
    missing_time_message = ""
    is_off_saturday_worked = False

    if record:
        check_in = record.check_in
        check_out = record.check_out
        leave_reason = record.leave_reason
        notes = record.notes

        if record.status == 'weekly_off':
            status_label = "Weekly Off"
            badge_type = "weekly_off"
        elif record.status in LEAVE_STATUS_LABELS:
            status_label = LEAVE_STATUS_LABELS[record.status]
            badge_type = "leave"
            leave_type = record.status
        elif record.status == 'present':
            if check_in and check_out:
                if check_out <= check_in:
                    status_label = "Invalid Times"
                    badge_type = "missing"
                elif is_saturday and saturday_type == 'not_set':
                    # Not Set Saturday remains outside performance calculations until classified
                    worked_minutes = 0
                    status_label = "Schedule Not Set"
                    badge_type = "not_set"
                elif is_saturday and saturday_type == 'off':
                    # Off Saturday completed Present receives Extra Credit with no daily target
                    worked_minutes = calculate_daily_working_minutes(check_in, check_out)
                    required_minutes = 0
                    remaining_minutes = 0
                    extra_minutes = worked_minutes
                    is_off_saturday_worked = (worked_minutes > 0)
                    status_label = "Target Achieved" if worked_minutes > 0 else "Off Saturday"
                    badge_type = "achieved" if worked_minutes > 0 else "weekly_off"
                elif is_configured_weekly_off:
                    # Sunday / configured Weekly Off: non-working day, no target, no Extra Credit
                    worked_minutes = 0
                    required_minutes = 0
                    remaining_minutes = 0
                    extra_minutes = 0
                    status_label = "Weekly Off"
                    badge_type = "weekly_off"
                else:
                    worked_minutes = calculate_daily_working_minutes(check_in, check_out)
                    required_minutes = target_minutes
                    if worked_minutes >= required_minutes:
                        remaining_minutes = 0
                        extra_minutes = worked_minutes - required_minutes
                        status_label = "Target Achieved"
                        badge_type = "achieved"
                    else:
                        remaining_minutes = required_minutes - worked_minutes
                        extra_minutes = 0
                        status_label = "Below Target"
                        badge_type = "below"
            elif check_in and not check_out:
                status_label = "Checkout Missing"
                badge_type = "missing"
                missing_time_type = "checkout"
                missing_time_message = "This day's Check-out has not been entered yet."
            elif check_out and not check_in:
                status_label = "Check-in Missing"
                badge_type = "missing"
                missing_time_type = "checkin"
                missing_time_message = "This day's Check-in has not been entered yet."
            else:
                status_label = "Incomplete Entry"
                badge_type = "missing"
    else:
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
            status_label = "Not Entered"
            badge_type = "missing"
        elif is_today:
            status_label = "Not Entered"
            badge_type = "missing"
        else:
            status_label = "Upcoming"
            badge_type = "upcoming"

    progress_pct = 0
    if required_minutes > 0:
        progress_pct = min(100, round((worked_minutes / required_minutes) * 100))

    is_off_saturday = bool(is_saturday and saturday_type == 'off')
    is_calendar_non_working_day = bool(is_configured_weekly_off or (is_saturday and saturday_type in ('off', 'not_set')))

    # Determine persistent progress graph display state
    is_non_working_day = bool(
        (record and record.status in LEAVE_STATUS_LABELS)
        or (record and record.status == 'weekly_off')
        or is_calendar_non_working_day
    )

    if required_minutes > 0:
        progress_state = 'active'
        progress_applicable = True
        progress_show_two_color = True
        progress_completed_formatted = format_duration(worked_minutes)
        progress_remaining_formatted = format_duration(remaining_minutes)
        progress_completed_hhmm = format_hhmm(worked_minutes)
        progress_remaining_hhmm = format_hhmm(remaining_minutes)
        progress_pct_display = f"{progress_pct}%"
    elif is_off_saturday_worked:
        progress_state = 'off_saturday_worked'
        progress_applicable = False
        progress_show_two_color = True
        progress_completed_formatted = format_duration(worked_minutes)
        progress_remaining_formatted = 'No Daily Target'
        progress_completed_hhmm = format_hhmm(worked_minutes)
        progress_remaining_hhmm = '00:00'
        progress_pct = 100
        progress_pct_display = 'No Daily Target'
    elif record and record.status == 'present' and not is_non_working_day:
        # Incomplete Present on a working day: 00:00 completed, full configured target remaining
        progress_state = 'incomplete'
        progress_applicable = True
        progress_show_two_color = True
        progress_completed_formatted = '00h 00m'
        progress_remaining_formatted = target_formatted
        progress_completed_hhmm = '00:00'
        progress_remaining_hhmm = format_hhmm(target_minutes)
        progress_pct_display = '0%'
    elif record is None and not is_non_working_day and not is_future:
        # Unrecorded working day (initial state with no Check-in): Green 00:00, Red full target
        progress_state = 'unrecorded'
        progress_applicable = True
        progress_show_two_color = True
        progress_completed_formatted = '00h 00m'
        progress_remaining_formatted = target_formatted
        progress_completed_hhmm = '00:00'
        progress_remaining_hhmm = format_hhmm(target_minutes)
        progress_pct_display = '0%'
    else:
        progress_state = 'not_applicable'
        progress_applicable = False
        progress_show_two_color = False
        progress_completed_formatted = '00h 00m'
        progress_remaining_formatted = 'Not Applicable'
        progress_completed_hhmm = '00:00'
        progress_remaining_hhmm = '00:00'
        progress_pct_display = 'Not Applicable'

    progress_remaining_pct = max(0, 100 - progress_pct)

    return {
        'date': target_date,
        'weekday_name': target_date.strftime('%A'),
        'is_today': is_today,
        'is_past': is_past,
        'is_future': is_future,
        'is_saturday': is_saturday,
        'is_off_saturday': is_off_saturday,
        'is_non_working_day': is_non_working_day,
        'is_calendar_non_working_day': is_calendar_non_working_day,
        'saturday_type': saturday_type,
        'saturday_label': saturday_label,
        'is_in_progress': False,
        'status_label': status_label,
        'badge_type': badge_type,
        'leave_type': leave_type,
        'missing_time_type': missing_time_type,
        'missing_time_message': missing_time_message,
        'record': record,
        'check_in': check_in,
        'check_out': check_out,
        'leave_reason': leave_reason,
        'notes': notes,
        'worked_minutes': worked_minutes,
        'worked_formatted': format_duration(worked_minutes),
        'required_minutes': required_minutes,
        'required_formatted': format_duration(required_minutes),
        'configured_target_minutes': target_minutes,
        'configured_target_formatted': target_formatted,
        'remaining_minutes': remaining_minutes,
        'remaining_formatted': format_duration(remaining_minutes),
        'extra_minutes': extra_minutes,
        'extra_formatted': format_duration(extra_minutes),
        'is_off_saturday_worked': is_off_saturday_worked,
        'progress_pct': progress_pct,
        'progress_remaining_pct': progress_remaining_pct,
        'progress_pct_display': progress_pct_display,
        'progress_state': progress_state,
        'progress_applicable': progress_applicable,
        'progress_show_two_color': progress_show_two_color,
        'progress_completed_formatted': progress_completed_formatted,
        'progress_remaining_formatted': progress_remaining_formatted,
        'progress_completed_hhmm': progress_completed_hhmm,
        'progress_remaining_hhmm': progress_remaining_hhmm,
    }


def is_day_eligible_for_target(d, record, settings, saturday_schedule=None):
    """
    A day is an eligible working day ONLY when a complete Present record is manually saved
    on a non-off weekday or a manually classified Working Saturday.
    """
    if not is_complete_present_record(record):
        return False

    if d.weekday() == 5:
        sched = _resolve_saturday_schedule(d, settings, saturday_schedule)
        return bool(sched and sched.saturday_type == 'working')

    if is_weekly_off_day(d, settings, saturday_schedule):
        return False

    return True


def _is_off_day_extra_credit(d, record, settings, saturday_schedule=None):
    """
    Only completed Present attendance on an Off Saturday contributes extra credit
    to Total Hours Worked and Monthly Balance, while remaining excluded from
    Eligible Workdays and Weekly/Monthly Averages.
    Sunday / configured Weekly Off does not receive extra credit.
    """
    if not is_complete_present_record(record):
        return False

    if d.weekday() == 5:
        sched = _resolve_saturday_schedule(d, settings, saturday_schedule)
        return bool(sched and sched.saturday_type == 'off')

    return False


def get_month_calendar_days(year, month):
    """Returns a list of all date objects for the specified year and month."""
    num_days = calendar.monthrange(year, month)[1]
    return [date(year, month, day) for day in range(1, num_days + 1)]


def calculate_weekly_summary(start_date, end_date, records_by_date, settings, current_dt=None, saturday_schedules_dict=None):
    """
    Calculates weekly average working hours for a given week range (Mon to Sun).
    Only completed eligible Present records contribute to Eligible Workdays and Weekly Average.
    Completed Present on Off Saturday / Weekly Off counts as extra credit in total_worked_minutes
    and balance_minutes, without affecting average numerator or denominator.
    """
    if current_dt is None:
        current_dt = get_current_datetime()

    if saturday_schedules_dict is None:
        user_id = getattr(settings, 'user_id', None)
        qs = SaturdaySchedule.objects.filter(date__range=(start_date, end_date))
        if user_id:
            qs = qs.filter(user_id=user_id)
        saturday_schedules_dict = {s.date: s for s in qs}

    curr = start_date
    week_dates = []
    while curr <= end_date:
        week_dates.append(curr)
        curr += timedelta(days=1)

    eligible_worked_minutes = 0
    extra_credit_minutes = 0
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
        day_summary = calculate_daily_summary(d, record, settings, current_dt, sat_sched)
        days_data.append(day_summary)

        if is_eligible:
            eligible_days_count += 1
            eligible_worked_minutes += day_summary['worked_minutes']
        elif _is_off_day_extra_credit(d, record, settings, sat_sched):
            extra_credit_minutes += day_summary['worked_minutes']

    target_minutes = get_user_daily_target_minutes(settings)
    total_worked_minutes = eligible_worked_minutes + extra_credit_minutes
    required_weekly_minutes = eligible_days_count * target_minutes

    if eligible_days_count > 0:
        avg_minutes = int(round(eligible_worked_minutes / eligible_days_count))
    else:
        avg_minutes = 0

    balance_minutes = total_worked_minutes - required_weekly_minutes
    is_achieved = (avg_minutes >= target_minutes) if eligible_days_count > 0 else False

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


def calculate_monthly_summary(year, month, user, settings=None, current_dt=None):
    """
    Computes complete monthly overview and analytics for the given user, month, and year.
    All queries are strictly scoped to `user`.
    """
    if settings is None:
        settings = AttendanceSettings.get_for_user(user)

    if current_dt is None:
        current_dt = get_current_datetime()
    today = current_dt.date()

    month_days = get_month_calendar_days(year, month)
    start_date = month_days[0]
    end_date = month_days[-1]

    records = AttendanceRecord.objects.filter(user=user, date__range=(start_date, end_date))
    records_by_date = {r.date: r for r in records}

    saturday_schedules = SaturdaySchedule.objects.filter(user=user, date__range=(start_date, end_date))
    saturday_schedules_dict = {s.date: s for s in saturday_schedules}

    month_saturdays = [d for d in month_days if d.weekday() == 5]
    total_saturdays_count = len(month_saturdays)
    working_saturdays_count = sum(
        1 for d in month_saturdays
        if saturday_schedules_dict.get(d) and saturday_schedules_dict[d].saturday_type == 'working'
    )
    off_saturdays_count = sum(
        1 for d in month_saturdays
        if saturday_schedules_dict.get(d) and saturday_schedules_dict[d].saturday_type == 'off'
    )
    pending_saturdays_count = sum(
        1 for d in month_saturdays
        if not saturday_schedules_dict.get(d) or saturday_schedules_dict[d].saturday_type not in ('working', 'off')
    )
    has_unclassified_saturdays = (pending_saturdays_count > 0)

    is_current_month = (year == today.year and month == today.month)
    is_past_month = (date(year, month, end_date.day) < today.replace(day=1))
    is_future_month = (date(year, month, 1) > today)

    daily_summaries = []
    total_eligible_days = 0
    eligible_worked_minutes = 0
    extra_credit_minutes = 0

    leave_records = []
    leave_counts_by_type = {
        'company_leave': 0,
        'paid_leave': 0,
        'unpaid_leave': 0,
    }
    weekly_off_dates = []
    incomplete_records = []

    for d in month_days:
        record = records_by_date.get(d)
        sat_sched = saturday_schedules_dict.get(d)
        is_eligible = is_day_eligible_for_target(d, record, settings, sat_sched)
        day_sum = calculate_daily_summary(d, record, settings, current_dt, sat_sched)
        daily_summaries.append(day_sum)

        if record and record.status in LEAVE_STATUS_LABELS:
            leave_counts_by_type[record.status] += 1
            leave_records.append({
                'date': d,
                'status': record.status,
                'label': LEAVE_STATUS_LABELS[record.status],
                'reason': record.leave_reason or 'No reason provided',
            })

        if day_sum['missing_time_type']:
            incomplete_records.append({
                'date': d,
                'status_label': day_sum['status_label'],
                'message': day_sum['missing_time_message'],
            })

        if day_sum['badge_type'] == 'weekly_off':
            weekly_off_dates.append(d)

        if is_eligible:
            total_eligible_days += 1
            eligible_worked_minutes += day_sum['worked_minutes']
        elif _is_off_day_extra_credit(d, record, settings, sat_sched):
            extra_credit_minutes += day_sum['worked_minutes']

    target_minutes = get_user_daily_target_minutes(settings)
    total_actual_worked_minutes = eligible_worked_minutes + extra_credit_minutes
    total_monthly_target_minutes = total_eligible_days * target_minutes

    if total_eligible_days > 0:
        monthly_avg_minutes = int(round(eligible_worked_minutes / total_eligible_days))
    else:
        monthly_avg_minutes = 0

    monthly_balance_minutes = total_actual_worked_minutes - total_monthly_target_minutes

    # Unrecorded dates (past, today, future) are never projected into target
    remaining_eligible_days = 0
    remaining_required_minutes = max(0, total_monthly_target_minutes - total_actual_worked_minutes)
    remaining_daily_avg_minutes = 0
    exceeds_max_window = False
    target_not_achievable = False
    remaining_daily_avg_formatted = format_duration(0)

    if total_monthly_target_minutes > 0:
        monthly_progress_pct = min(100, round((total_actual_worked_minutes / total_monthly_target_minutes) * 100))
    else:
        monthly_progress_pct = 0

    # Weekly Summaries (Monday - Sunday within month boundaries)
    weekly_summaries = []
    week_num = 1
    curr_week_start = month_days[0]
    while curr_week_start <= end_date:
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

    # Calendar Grid
    calendar_grid = []
    month_cal = calendar.monthcalendar(year, month)
    daily_dict = {ds['date'].day: ds for ds in daily_summaries}
    for week in month_cal:
        week_days = []
        for day_num in week:
            if day_num == 0:
                week_days.append(None)
            else:
                week_days.append(daily_dict[day_num])
        calendar_grid.append(week_days)

    # Chart Payload
    daily_chart_labels = []
    daily_chart_values = []
    daily_chart_colors = []
    for ds in daily_summaries:
        daily_chart_labels.append(ds['date'].strftime('%d %b'))
        daily_chart_values.append(round(ds['worked_minutes'] / 60.0, 2))

        if ds['badge_type'] == 'achieved':
            daily_chart_colors.append('#22c55e')
        elif ds['badge_type'] == 'below':
            daily_chart_colors.append('#ef4444')
        elif ds['badge_type'] == 'leave':
            daily_chart_colors.append('#3b82f6')
        elif ds['badge_type'] == 'weekly_off':
            daily_chart_colors.append('#9ca3af')
        elif ds['badge_type'] == 'not_set':
            daily_chart_colors.append('#f59e0b')
        elif ds['badge_type'] == 'missing':
            daily_chart_colors.append('#f87171')
        else:
            daily_chart_colors.append('#e5e7eb')

    weekly_chart_labels = [w['week_title'] for w in weekly_summaries]
    weekly_chart_values = [round(w['average_minutes'] / 60.0, 2) for w in weekly_summaries]
    weekly_chart_colors = ['#22c55e' if w['is_achieved'] else '#ef4444' for w in weekly_summaries]

    month_name = calendar.month_name[month]
    target_hours_formatted = format_duration(target_minutes)

    return {
        'year': year,
        'month': month,
        'month_name': month_name,
        'is_current_month': is_current_month,
        'is_past_month': is_past_month,
        'is_future_month': is_future_month,

        'total_actual_worked_minutes': total_actual_worked_minutes,
        'total_actual_worked_formatted': format_duration(total_actual_worked_minutes),

        'total_monthly_target_minutes': total_monthly_target_minutes,
        'total_monthly_target_formatted': format_duration(total_monthly_target_minutes),

        'monthly_avg_minutes': monthly_avg_minutes,
        'monthly_avg_formatted': format_duration(monthly_avg_minutes),
        'monthly_avg_target_formatted': target_hours_formatted,
        'is_monthly_target_achieved': monthly_avg_minutes >= target_minutes if total_eligible_days > 0 else False,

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

        'saturday_summary': {
            'total': total_saturdays_count,
            'working': working_saturdays_count,
            'off': off_saturdays_count,
            'pending': pending_saturdays_count,
            'is_provisional': has_unclassified_saturdays,
        },
        'calendar_grid': calendar_grid,
        'is_provisional': has_unclassified_saturdays,

        'total_days_in_month': len(month_days),
        'total_eligible_days': total_eligible_days,
        'elapsed_eligible_days': total_eligible_days,
        'monthly_progress_pct': monthly_progress_pct,

        'daily_summaries': daily_summaries,
        'weekly_summaries': weekly_summaries,
        'leave_records': leave_records,
        'leave_counts_by_type': leave_counts_by_type,
        'total_leave_days': len(leave_records),
        'total_weekly_off_days': len(weekly_off_dates),
        'incomplete_records': incomplete_records,

        'daily_chart_labels': daily_chart_labels,
        'daily_chart_values': daily_chart_values,
        'daily_chart_colors': daily_chart_colors,
        'weekly_chart_labels': weekly_chart_labels,
        'weekly_chart_values': weekly_chart_values,
        'weekly_chart_colors': weekly_chart_colors,
    }


def get_recent_time_suggestions(user, target_date, limit=5):
    """
    Returns separate lists of up to `limit` distinct historical Check-in and Check-out
    times for `user` across the previous 7 calendar days relative to `target_date`.
    Excludes leaves, weekly offs, null times, and `target_date` itself.
    Ordered by most recent historical occurrence first.
    """
    window_start = target_date - timedelta(days=7)
    window_end = target_date - timedelta(days=1)

    records = (
        AttendanceRecord.objects.filter(
            user=user,
            status='present',
            date__range=(window_start, window_end),
        )
        .exclude(date=target_date)
        .order_by('-date')
    )

    check_ins = []
    seen_in = set()
    check_outs = []
    seen_out = set()

    for rec in records:
        if rec.check_in is not None and len(check_ins) < limit:
            val = rec.check_in.strftime('%H:%M')
            if val not in seen_in:
                seen_in.add(val)
                check_ins.append({
                    'value': val,
                    'label': rec.check_in.strftime('%I:%M %p'),
                })

        if rec.check_out is not None and len(check_outs) < limit:
            val = rec.check_out.strftime('%H:%M')
            if val not in seen_out:
                seen_out.add(val)
                check_outs.append({
                    'value': val,
                    'label': rec.check_out.strftime('%I:%M %p'),
                })

        if len(check_ins) >= limit and len(check_outs) >= limit:
            break

    return {
        'check_in': check_ins,
        'check_out': check_outs,
    }
