# Graph Report - company attandance  (2026-11-14)

## Corpus Check
- 21 files · ~21,815 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 2 file(s) not represented in the graph (top: (none) 1, .css 1)

## Summary
- 188 nodes · 352 edges · 16 communities (8 shown, 8 thin omitted)
- Extraction: 96% EXTRACTED · 4% INFERRED · 0% AMBIGUOUS · INFERRED: 15 edges (avg confidence: 0.92)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- AttendanceEntryForm
- AttendanceSettings
- DailyCalculationTests
- SaturdaySchedulingAndCeilingDivisionTests
- views.py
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
9. `get_current_datetime()` - 13 edges
10. `get_current_date()` - 13 edges

## Surprising Connections (you probably didn't know these)
- `AttendanceEntryForm` --uses--> `AttendanceRecord`  [INFERRED]
  attendance/forms.py → attendance/models.py
- `calculate_monthly_summary()` --uses--> `AttendanceRecord`  [INFERRED]
  attendance/services.py → attendance/models.py
- `calculate_monthly_summary()` --uses--> `AttendanceSettings`  [INFERRED]
  attendance/services.py → attendance/models.py
- `calculate_daily_summary()` --uses--> `SaturdaySchedule`  [INFERRED]
  attendance/services.py → attendance/models.py
- `calculate_monthly_summary()` --uses--> `SaturdaySchedule`  [INFERRED]
  attendance/services.py → attendance/models.py

## Import Cycles
- None detected.

## Communities (16 total, 8 thin omitted)

### Community 0 - "AttendanceEntryForm"
Cohesion: 0.15
Nodes (6): AttendanceRecord, Meta, AttendanceSettings, Meta, calculate_daily_summary(), PostImplementationLogicAuditTests

### Community 1 - "AttendanceSettings"
Cohesion: 0.12
Nodes (9): SaturdayScheduleForm, Meta, SaturdaySchedule, Meta, calculate_live_progress_minutes(), calculate_weekly_summary(), clip_time_to_window(), is_day_eligible_for_target() (+1 more)

### Community 2 - "DailyCalculationTests"
Cohesion: 0.11
Nodes (5): AttendanceSettingsForm, analytics_view(), entry_view(), saturday_schedule_view(), settings_view()

### Community 4 - "views.py"
Cohesion: 0.19
Nodes (3): calculate_monthly_summary(), get_month_calendar_days(), WeeklyAndMonthlyCalculationTests

### Community 5 - "tests.py"
Cohesion: 0.23
Nodes (3): calculate_daily_working_minutes(), format_duration(), DailyCalculationTests

### Community 7 - "forms.py"
Cohesion: 0.23
Nodes (4): AttendanceEntryForm, Meta, get_current_date(), get_current_datetime()

### Community 11 - "entry.js"
Cohesion: 0.39
Nodes (7): closeModal(), hasUnsavedChanges(), openModal(), populateYearSelect(), renderCalendar(), safeNavigate(), syncAndRender()

### Community 16 - "models.py"
Cohesion: 0.22
Nodes (5): AttendanceRecordAdmin, AttendanceSettingsAdmin, SaturdayScheduleAdmin, Migration, Migration

## Knowledge Gaps
- **8 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `calculate_monthly_summary()` connect `views.py` to `AttendanceEntryForm`, `AttendanceSettings`, `DailyCalculationTests`, `SaturdaySchedulingAndCeilingDivisionTests`, `tests.py`, `forms.py`?**
  _High betweenness centrality (0.108) - this node is a cross-community bridge._
- **Are the 2 inferred relationships involving `calculate_daily_summary()` (e.g. with `AttendanceSettings` and `SaturdaySchedule`) actually correct?**
  _`calculate_daily_summary()` has 2 INFERRED edges - model-reasoned connections that need verification._
- **Should `AttendanceSettings` be split into smaller, more focused modules?**
  _Cohesion score 0.12 - nodes in this community are weakly interconnected._
- **Why does `calculate_daily_summary()` connect `AttendanceEntryForm` to `AttendanceSettings`, `DailyCalculationTests`, `SaturdaySchedulingAndCeilingDivisionTests`, `views.py`, `tests.py`, `forms.py`?**
  _High betweenness centrality (0.080) - this node is a cross-community bridge._
- **Are the 3 inferred relationships involving `calculate_monthly_summary()` (e.g. with `AttendanceRecord` and `AttendanceSettings`) actually correct?**
  _`calculate_monthly_summary()` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Should `DailyCalculationTests` be split into smaller, more focused modules?**
  _Cohesion score 0.11 - nodes in this community are weakly interconnected._
- **Why does `SaturdaySchedulingAndCeilingDivisionTests` connect `SaturdaySchedulingAndCeilingDivisionTests` to `AttendanceSettings`, `DailyCalculationTests`, `ViewIntegrationTests`, `forms.py`?**
  _High betweenness centrality (0.075) - this node is a cross-community bridge._