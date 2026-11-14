import json
from datetime import date, datetime, timedelta
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from .forms import AttendanceEntryForm, AttendanceSettingsForm, SaturdayScheduleForm
from .models import AttendanceRecord, AttendanceSettings, SaturdaySchedule
from .services import (
    DAILY_TARGET_MINUTES,
    MAX_DAILY_MINUTES,
    WINDOW_END,
    WINDOW_START,
    calculate_daily_summary,
    calculate_monthly_summary,
    format_duration,
    get_current_date,
    get_current_datetime,
    is_weekly_off_day,
)


def entry_view(request, date_str=None):
    """
    Primary Page: Daily Attendance Entry.
    Loads attendance for selected date (defaults to today in Asia/Kolkata),
    handles navigation (prev/next/picker), form submission, and summary display.
    """
    settings = AttendanceSettings.get_settings()
    today = get_current_date()

    # Parse target date
    target_date = today
    if not date_str and request.GET.get('date'):
        date_str = request.GET.get('date')

    if date_str:
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            target_date = today

    prev_date = target_date - timedelta(days=1)
    next_date = target_date + timedelta(days=1)

    record = AttendanceRecord.objects.filter(date=target_date).first()

    # Saturday schedule lookup
    saturday_schedule = None
    if target_date.weekday() == 5:
        saturday_schedule = SaturdaySchedule.objects.filter(date=target_date).first()

    if request.method == "POST":
        form = AttendanceEntryForm(request.POST, instance=record, target_date=target_date)
        if form.is_valid():
            record = form.save(commit=False)
            record.date = target_date
            record.save()
            messages.success(
                request,
                f"Attendance for {target_date.strftime('%A, %d %B %Y')} saved successfully!"
            )
            return redirect(reverse('entry_date', kwargs={'date_str': target_date.strftime('%Y-%m-%d')}))
    else:
        if record:
            form = AttendanceEntryForm(instance=record, target_date=target_date)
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
            form = AttendanceEntryForm(initial={'status': initial_status}, target_date=target_date)

    daily_summary = calculate_daily_summary(target_date, record, settings, saturday_schedule=saturday_schedule)

    all_recorded_dates = list(AttendanceRecord.objects.values_list('date', flat=True))
    recorded_dates_json = json.dumps([d.strftime('%Y-%m-%d') for d in all_recorded_dates])

    context = {
        'page_title': 'Daily Attendance Entry',
        'target_date': target_date,
        'target_date_iso': target_date.strftime('%Y-%m-%d'),
        'target_date_display': target_date.strftime('%A, %d %B %Y'),
        'today_iso': today.strftime('%Y-%m-%d'),
        'prev_date_iso': prev_date.strftime('%Y-%m-%d'),
        'next_date_iso': next_date.strftime('%Y-%m-%d'),
        'is_today': (target_date == today),
        'is_future': (target_date > today),
        'is_saturday': (target_date.weekday() == 5),
        'saturday_schedule': saturday_schedule,
        'recorded_dates_json': recorded_dates_json,
        'form': form,
        'record': record,
        'daily_summary': daily_summary,
    }
    return render(request, 'attendance/entry.html', context)


def saturday_schedule_view(request):
    """
    Saves or updates Saturday classification directly from the monthly calendar.
    Accepts date and saturday_type ('working' or 'off').
    Supports both AJAX and standard POST.
    """
    if request.method == "POST":
        date_str = request.POST.get('date')
        saturday_type = request.POST.get('saturday_type')

        if not date_str or not saturday_type:
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                return JsonResponse({'success': False, 'error': 'Date and Saturday type are required.'}, status=400)
            messages.error(request, 'Date and Saturday type are required.')
            return redirect('analytics')

        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                return JsonResponse({'success': False, 'error': 'Invalid date format.'}, status=400)
            messages.error(request, 'Invalid date format.')
            return redirect('analytics')

        if target_date.weekday() != 5:
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                return JsonResponse({'success': False, 'error': 'Only Saturday dates can be scheduled.'}, status=400)
            messages.error(request, 'Only Saturday dates can be scheduled.')
            return redirect('analytics')

        if saturday_type not in ('working', 'off'):
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                return JsonResponse({'success': False, 'error': 'Invalid Saturday classification type.'}, status=400)
            messages.error(request, 'Invalid Saturday classification type.')
            return redirect('analytics')

        schedule, _ = SaturdaySchedule.objects.update_or_create(
            date=target_date,
            defaults={'saturday_type': saturday_type}
        )

        type_label = "Working Saturday" if saturday_type == 'working' else "Off Saturday"
        msg = f"{target_date.strftime('%d %B %Y')} successfully set to {type_label}."

        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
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


def analytics_view(request):
    """
    Analytics Page: Provides month & year selector, overview cards, Chart.js graphs,
    weekly breakdown, monthly calendar grid, attendance history table, and leave tracking.
    """
    settings = AttendanceSettings.get_settings()
    today = get_current_date()

    # Read selected month & year from query params, default to current month
    try:
        selected_year = int(request.GET.get('year', today.year))
    except (TypeError, ValueError):
        selected_year = today.year

    try:
        selected_month = int(request.GET.get('month', today.month))
    except (TypeError, ValueError):
        selected_month = today.month

    # Bound month between 1 and 12
    if selected_month < 1 or selected_month > 12:
        selected_month = today.month

    monthly_data = calculate_monthly_summary(selected_year, selected_month, settings)

    # Prepare month & year dropdown options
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
        'daily_target_hours': round(DAILY_TARGET_MINUTES / 60.0, 2),
    }
    return render(request, 'attendance/analytics.html', context)


def settings_view(request):
    """
    Settings Page: Weekly off selection, leave policy configuration,
    and read-only attendance rules.
    """
    settings = AttendanceSettings.get_settings()

    if request.method == "POST":
        form = AttendanceSettingsForm(request.POST, instance=settings)
        if form.is_valid():
            form.save(settings)
            messages.success(request, "Settings updated successfully! Calculations have been updated.")
            return redirect('settings')
    else:
        form = AttendanceSettingsForm(instance=settings)

    read_only_rules = [
        {'label': 'Daily Target', 'value': '09h 15m (555 minutes)'},
        {'label': 'Attendance Window Starts', 'value': '08:30 AM'},
        {'label': 'Attendance Window Ends', 'value': '07:30 PM'},
        {'label': 'Maximum Countable Hours Per Day', 'value': '11h 00m (660 minutes)'},
        {'label': 'Timezone', 'value': 'Asia/Kolkata'},
        {'label': 'Saturday Policy', 'value': 'Managed per-date directly from Monthly Calendar'},
    ]

    context = {
        'page_title': 'Attendance Settings',
        'form': form,
        'read_only_rules': read_only_rules,
    }
    return render(request, 'attendance/settings.html', context)



from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_safe

@csrf_exempt
@require_safe
def health(request):
    """
    Application liveness endpoint for external uptime monitors.
    Returns lightweight JSON with status 200 without DB operations.
    """
    return JsonResponse({
        "status": "ok",
        "message": "Application is running successfully."
    })


