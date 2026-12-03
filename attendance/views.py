import json
from datetime import date, datetime, timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_safe

from .forms import AttendanceEntryForm, AttendanceSettingsForm
from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule
from .services import (
    calculate_daily_summary,
    calculate_expected_checkout,
    calculate_monthly_summary,
    format_duration,
    get_current_date,
    get_current_datetime,
    get_recent_time_suggestions,
    get_user_daily_target_minutes,
    is_weekly_off_day,
)


@login_required
def entry_view(request, date_str=None):
    """
    Primary Page: Daily Attendance Entry (strictly scoped to request.user).
    Loads attendance for selected date, handles navigation, independent check-in/out saving,
    Default Logout confirmation validation, and historical suggestions.
    """
    settings = AttendanceSettings.get_for_user(request.user)
    now_dt = get_current_datetime()
    today = now_dt.date()

    raw_date_str = date_str or request.GET.get('date')
    target_date = today
    invalid_date_error = None

    if raw_date_str:
        try:
            target_date = datetime.strptime(raw_date_str, "%Y-%m-%d").date()
        except ValueError:
            invalid_date_error = f"Invalid date '{raw_date_str}'. Please select a valid YYYY-MM-DD date."
            target_date = today

    prev_date = target_date - timedelta(days=1)
    next_date = target_date + timedelta(days=1)

    record = AttendanceRecord.objects.filter(user=request.user, date=target_date).first()

    saturday_schedule = None
    if target_date.weekday() == 5:
        saturday_schedule = SaturdaySchedule.objects.filter(user=request.user, date=target_date).first()

    if request.method == "POST":
        if invalid_date_error:
            messages.error(request, invalid_date_error)
            return redirect('entry')

        apply_default_login = (request.POST.get('apply_default_login') == '1')
        apply_default_logout = (request.POST.get('apply_default_logout') == '1')
        form = AttendanceEntryForm(
            request.POST,
            instance=record,
            target_date=target_date,
            user=request.user,
            settings=settings,
            apply_default_login=apply_default_login,
            apply_default_logout=apply_default_logout,
        )
        if form.is_valid():
            saved_record = form.save(commit=False)
            saved_record.user = request.user
            saved_record.date = target_date
            saved_record.save()
            messages.success(
                request,
                f"Attendance for {target_date.strftime('%A, %d %B %Y')} saved successfully!",
            )
            return redirect(reverse('entry_date', kwargs={'date_str': target_date.strftime('%Y-%m-%d')}))
    else:
        if record:
            form = AttendanceEntryForm(instance=record, target_date=target_date, user=request.user, settings=settings)
        else:
            if target_date.weekday() == 5:
                if saturday_schedule and saturday_schedule.saturday_type == 'working':
                    initial_status = 'present'
                elif saturday_schedule and saturday_schedule.saturday_type == 'off':
                    initial_status = 'weekly_off'
                else:
                    initial_status = 'present'
            else:
                initial_status = 'weekly_off' if is_weekly_off_day(target_date, settings) else 'present'
            form = AttendanceEntryForm(
                initial={'status': initial_status},
                target_date=target_date,
                user=request.user,
                settings=settings,
            )

    daily_summary = calculate_daily_summary(
        target_date,
        record,
        settings,
        current_dt=now_dt,
        saturday_schedule=saturday_schedule,
    )

    all_recorded_dates = list(
        AttendanceRecord.objects.filter(user=request.user).values_list('date', flat=True)
    )
    recorded_dates_json = json.dumps([d.strftime('%Y-%m-%d') for d in all_recorded_dates])

    suggestions = get_recent_time_suggestions(request.user, target_date, limit=5)

    daily_working_minutes = get_user_daily_target_minutes(settings)
    daily_working_formatted = format_duration(daily_working_minutes)

    initial_check_in = None
    if form.is_bound:
        raw_check_in = form['check_in'].value()
        if raw_check_in:
            for time_fmt in ('%H:%M', '%H:%M:%S'):
                try:
                    initial_check_in = datetime.strptime(raw_check_in.strip(), time_fmt).time()
                    break
                except ValueError:
                    continue
    elif record and record.check_in:
        initial_check_in = record.check_in

    expected_checkout = calculate_expected_checkout(initial_check_in, daily_working_minutes)

    context = {
        'page_title': 'Daily Attendance Entry',
        'target_date': target_date,
        'target_date_iso': target_date.strftime('%Y-%m-%d'),
        'target_date_display': target_date.strftime('%A, %d %B %Y'),
        'today_iso': today.strftime('%Y-%m-%d'),
        'now_time_iso': now_dt.strftime('%H:%M'),
        'prev_date_iso': prev_date.strftime('%Y-%m-%d'),
        'next_date_iso': next_date.strftime('%Y-%m-%d'),
        'is_today': (target_date == today),
        'is_future': (target_date > today),
        'is_saturday': (target_date.weekday() == 5),
        'saturday_schedule': saturday_schedule,
        'recorded_dates_json': recorded_dates_json,
        'invalid_date_error': invalid_date_error,
        'default_login_enabled': settings.default_login_enabled and settings.default_login_time is not None,
        'default_login_time_iso': settings.default_login_time.strftime('%H:%M') if settings.default_login_time else '',
        'default_login_time_display': settings.default_login_time.strftime('%I:%M %p') if settings.default_login_time else '',
        'default_logout_enabled': settings.default_logout_enabled and settings.default_logout_time is not None,
        'default_logout_time_iso': settings.default_logout_time.strftime('%H:%M') if settings.default_logout_time else '',
        'default_logout_time_display': settings.default_logout_time.strftime('%I:%M %p') if settings.default_logout_time else '',
        'daily_working_minutes': daily_working_minutes,
        'daily_working_formatted': daily_working_formatted,
        'expected_checkout': expected_checkout,
        'recent_check_in_suggestions': suggestions['check_in'],
        'recent_check_out_suggestions': suggestions['check_out'],
        'form': form,
        'record': record,
        'daily_summary': daily_summary,
    }
    status_code = 400 if invalid_date_error else 200
    return render(request, 'attendance/entry.html', context, status=status_code)


@login_required
def saturday_schedule_view(request):
    """
    Saves or updates user-specific Saturday classification directly from the monthly calendar.
    """
    if request.method == "POST":
        date_str = request.POST.get('date')
        saturday_type = request.POST.get('saturday_type')
        is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json'

        if not date_str or not saturday_type:
            if is_ajax:
                return JsonResponse({'success': False, 'error': 'Date and Saturday type are required.'}, status=400)
            messages.error(request, 'Date and Saturday type are required.')
            return redirect('analytics')

        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            if is_ajax:
                return JsonResponse({'success': False, 'error': 'Invalid date format.'}, status=400)
            messages.error(request, 'Invalid date format.')
            return redirect('analytics')

        if target_date.weekday() != 5:
            if is_ajax:
                return JsonResponse({'success': False, 'error': 'Only Saturday dates can be scheduled.'}, status=400)
            messages.error(request, 'Only Saturday dates can be scheduled.')
            return redirect('analytics')

        if saturday_type not in ('working', 'off'):
            if is_ajax:
                return JsonResponse({'success': False, 'error': 'Invalid Saturday classification type.'}, status=400)
            messages.error(request, 'Invalid Saturday classification type.')
            return redirect('analytics')

        SaturdaySchedule.objects.update_or_create(
            user=request.user,
            date=target_date,
            defaults={'saturday_type': saturday_type},
        )

        type_label = "Working Saturday" if saturday_type == 'working' else "Off Saturday"
        msg = f"{target_date.strftime('%d %B %Y')} successfully set to {type_label}."

        if is_ajax:
            return JsonResponse({
                'success': True,
                'message': msg,
                'date': target_date.strftime('%Y-%m-%d'),
                'saturday_type': saturday_type,
                'saturday_label': type_label,
            })

        messages.success(request, msg)
        return redirect(f"{reverse('analytics')}?year={target_date.year}&month={target_date.month}")

    return redirect('analytics')


@login_required
def analytics_view(request):
    """
    Analytics Page: User-scoped month & year overview, charts, calendar, and leave summary.
    """
    settings = AttendanceSettings.get_for_user(request.user)
    today = get_current_date()

    try:
        selected_year = int(request.GET.get('year', today.year))
    except (TypeError, ValueError):
        selected_year = today.year

    try:
        selected_month = int(request.GET.get('month', today.month))
    except (TypeError, ValueError):
        selected_month = today.month

    if selected_month < 1 or selected_month > 12:
        selected_month = today.month

    monthly_data = calculate_monthly_summary(selected_year, selected_month, request.user, settings)

    months_list = [
        {'number': m, 'name': date(2000, m, 1).strftime('%B')}
        for m in range(1, 13)
    ]
    current_year = today.year
    years_list = list(range(current_year - 2, current_year + 3))

    context = {
        'page_title': 'Attendance Analytics',
        'selected_year': selected_year,
        'selected_month': selected_month,
        'months_list': months_list,
        'years_list': years_list,
        'monthly': monthly_data,
        'calendar_grid': monthly_data.get('calendar_grid', []),
        'saturday_summary': monthly_data.get('saturday_summary', {}),
        'daily_chart_labels_json': json.dumps(monthly_data['daily_chart_labels']),
        'daily_chart_values_json': json.dumps(monthly_data['daily_chart_values']),
        'daily_chart_colors_json': json.dumps(monthly_data['daily_chart_colors']),
        'weekly_chart_labels_json': json.dumps(monthly_data['weekly_chart_labels']),
        'weekly_chart_values_json': json.dumps(monthly_data['weekly_chart_values']),
        'weekly_chart_colors_json': json.dumps(monthly_data['weekly_chart_colors']),
        'daily_target_hours': round(get_user_daily_target_minutes(settings) / 60.0, 4),
    }
    return render(request, 'attendance/analytics.html', context)


@login_required
def settings_view(request):
    """
    Settings Page: Per-user daily working hours, weekly off selection, Default Logout configuration,
    and read-only attendance rules.
    """
    settings = AttendanceSettings.get_for_user(request.user)

    if request.method == "POST":
        form = AttendanceSettingsForm(request.POST, instance=settings)
        if form.is_valid():
            form.save(settings)
            messages.success(request, "Settings updated successfully! Calculations have been updated.")
            return redirect('settings')
    else:
        form = AttendanceSettingsForm(instance=settings)

    target_minutes = get_user_daily_target_minutes(settings)
    daily_target_formatted = format_duration(target_minutes)

    read_only_rules = [
        {'label': 'Configured Daily Target', 'value': f'{daily_target_formatted} ({target_minutes} minutes)'},
        {'label': 'Attendance Window', 'value': 'Any time of day (no 08:30 AM / 07:30 PM restriction)'},
        {'label': 'Maximum Countable Hours Per Day', 'value': '11h 00m (660 minutes)'},
        {'label': 'Timezone', 'value': 'Asia/Kolkata'},
        {'label': 'Leave Policy', 'value': 'All leave types are excluded from attendance targets, averages and monthly balance.'},
        {'label': 'Saturday Policy', 'value': 'Managed per-date directly from Monthly Calendar'},
    ]

    context = {
        'page_title': 'Attendance Settings',
        'form': form,
        'daily_target_formatted': daily_target_formatted,
        'daily_target_minutes': target_minutes,
        'read_only_rules': read_only_rules,
    }
    return render(request, 'attendance/settings.html', context)


@csrf_exempt
@require_safe
def health(request):
    """
    Application liveness endpoint for external uptime monitors.
    Returns lightweight JSON with status 200 without DB operations.
    """
    return JsonResponse({
        "status": "ok",
        "message": "Application is running successfully.",
    })
