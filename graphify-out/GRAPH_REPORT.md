# Graph Report - company attandance  (2026-11-14)

## Corpus Check
- 22 files · ~22,848 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 3 file(s) not represented in the graph (top: .example 1, (none) 1, .css 1)

## Summary
- 200 nodes · 368 edges · 15 communities (8 shown, 7 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 16 edges (avg confidence: 0.89)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- AttendanceEntryForm
- AttendanceSettings
- views.py
- SaturdaySchedulingAndCeilingDivisionTests
- PostImplementationLogicAuditTests
- tests.py
- models.py
- forms.py
- WeeklyAndMonthlyCalculationTests
- entry.js
- ViewIntegrationTests
- models.py

## God Nodes (most connected - your core abstractions)
1. `calculate_daily_summary()` - 24 edges
2. `calculate_monthly_summary()` - 24 edges
3. `AttendanceSettings` - 17 edges
4. `SaturdaySchedule` - 17 edges
5. `AttendanceRecord` - 15 edges
6. `SaturdaySchedulingAndCeilingDivisionTests` - 14 edges
7. `DailyCalculationTests` - 13 edges
8. `format_duration()` - 13 edges
9. `get_current_date()` - 13 edges
10. `get_current_datetime()` - 13 edges

## Surprising Connections (you probably didn't know these)
- `AttendanceEntryForm` --uses--> `AttendanceRecord`  [INFERRED]
  attendance/forms.py → attendance/models.py
- `calculate_monthly_summary()` --uses--> `AttendanceRecord`  [INFERRED]
  attendance/services.py → attendance/models.py
- `calculate_monthly_summary()` --uses--> `AttendanceSettings`  [INFERRED]
  attendance/services.py → attendance/models.py
- `SaturdayScheduleForm` --uses--> `SaturdaySchedule`  [INFERRED]
  attendance/forms.py → attendance/models.py
- `calculate_daily_summary()` --uses--> `SaturdaySchedule`  [INFERRED]
  attendance/services.py → attendance/models.py

## Import Cycles
- None detected.

## Communities (15 total, 7 thin omitted)

### Community 0 - "AttendanceEntryForm"
Cohesion: 0.21
Nodes (5): AttendanceRecord, Meta, AttendanceSettings, Meta, calculate_daily_summary()

### Community 1 - "AttendanceSettings"
Cohesion: 0.11
Nodes (9): calculate_live_progress_minutes(), calculate_monthly_summary(), calculate_weekly_summary(), clip_time_to_window(), get_current_datetime(), get_month_calendar_days(), is_day_eligible_for_target(), is_weekly_off_day() (+1 more)

### Community 2 - "views.py"
Cohesion: 0.13
Nodes (3): analytics_view(), health(), saturday_schedule_view()

### Community 5 - "tests.py"
Cohesion: 0.29
Nodes (3): calculate_daily_working_minutes(), format_duration(), DailyCalculationTests

### Community 7 - "forms.py"
Cohesion: 0.15
Nodes (6): AttendanceEntryForm, Meta, SaturdayScheduleForm, Meta, get_current_date(), entry_view()

### Community 11 - "entry.js"
Cohesion: 0.39
Nodes (7): closeModal(), hasUnsavedChanges(), openModal(), populateYearSelect(), renderCalendar(), safeNavigate(), syncAndRender()

### Community 15 - "ViewIntegrationTests"
Cohesion: 0.10
Nodes (4): AttendanceSettingsForm, ModelAndFormValidationTests, ViewIntegrationTests, settings_view()

### Community 16 - "models.py"
Cohesion: 0.15
Nodes (7): AttendanceRecordAdmin, AttendanceSettingsAdmin, SaturdayScheduleAdmin, Migration, Migration, SaturdaySchedule, Meta

## Knowledge Gaps
- **7 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `calculate_monthly_summary()` connect `AttendanceSettings` to `AttendanceEntryForm`, `views.py`, `SaturdaySchedulingAndCeilingDivisionTests`, `PostImplementationLogicAuditTests`, `tests.py`, `ViewIntegrationTests`, `models.py`?**
  _High betweenness centrality (0.112) - this node is a cross-community bridge._
- **Are the 2 inferred relationships involving `calculate_daily_summary()` (e.g. with `AttendanceSettings` and `SaturdaySchedule`) actually correct?**
  _`calculate_daily_summary()` has 2 INFERRED edges - model-reasoned connections that need verification._
- **Should `AttendanceSettings` be split into smaller, more focused modules?**
  _Cohesion score 0.11290322580645161 - nodes in this community are weakly interconnected._
- **Why does `calculate_daily_summary()` connect `AttendanceEntryForm` to `AttendanceSettings`, `views.py`, `SaturdaySchedulingAndCeilingDivisionTests`, `PostImplementationLogicAuditTests`, `tests.py`, `forms.py`, `ViewIntegrationTests`, `models.py`?**
  _High betweenness centrality (0.082) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `calculate_monthly_summary()` (e.g. with `AttendanceRecord` and `AttendanceSettings`) actually correct?**
  _`calculate_monthly_summary()` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Should `views.py` be split into smaller, more focused modules?**
  _Cohesion score 0.12631578947368421 - nodes in this community are weakly interconnected._
- **Why does `SaturdaySchedulingAndCeilingDivisionTests` connect `SaturdaySchedulingAndCeilingDivisionTests` to `AttendanceSettings`, `forms.py`, `ViewIntegrationTests`?**
  _High betweenness centrality (0.082) - this node is a cross-community bridge._