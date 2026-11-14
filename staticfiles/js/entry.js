/**
 * Daily Attendance Entry interactive script:
 * - Dynamic form fields toggle based on attendance status (Present vs Leave vs Weekly Off)
 * - Interactive Month-Year-Date Picker Modal with fast jump, chevron nav, and indicators
 * - Unsaved form changes protection when navigating dates
 */

document.addEventListener('DOMContentLoaded', function () {
    // -------------------------------------------------------------------------
    // 1. Status and Form Fields Toggle
    // -------------------------------------------------------------------------
    const statusSelect = document.getElementById('id_status');
    const presentFields = document.getElementById('presentFields');
    const leaveFields = document.getElementById('leaveFields');

    function updateFieldVisibility() {
        if (!statusSelect) return;
        const val = statusSelect.value;

        if (val === 'present') {
            if (presentFields) presentFields.style.display = 'block';
            if (leaveFields) leaveFields.style.display = 'none';
        } else if (val === 'leave') {
            if (presentFields) presentFields.style.display = 'none';
            if (leaveFields) leaveFields.style.display = 'block';
        } else {
            // weekly_off or other
            if (presentFields) presentFields.style.display = 'none';
            if (leaveFields) leaveFields.style.display = 'none';
        }
    }

    if (statusSelect) {
        statusSelect.addEventListener('change', updateFieldVisibility);
        updateFieldVisibility();
    }

    // -------------------------------------------------------------------------
    // 2. Unsaved Form Changes Protection
    // -------------------------------------------------------------------------
    const checkInInput = document.getElementById('id_check_in');
    const checkOutInput = document.getElementById('id_check_out');
    const leaveReasonInput = document.getElementById('id_leave_reason');
    const notesInput = document.getElementById('id_notes');

    const formInitial = {
        status: statusSelect ? statusSelect.value : '',
        check_in: checkInInput ? checkInInput.value : '',
        check_out: checkOutInput ? checkOutInput.value : '',
        leave_reason: leaveReasonInput ? leaveReasonInput.value : '',
        notes: notesInput ? notesInput.value : ''
    };

    function hasUnsavedChanges() {
        if (statusSelect && statusSelect.value !== formInitial.status) return true;
        if (checkInInput && checkInInput.value !== formInitial.check_in) return true;
        if (checkOutInput && checkOutInput.value !== formInitial.check_out) return true;
        if (leaveReasonInput && leaveReasonInput.value !== formInitial.leave_reason) return true;
        if (notesInput && notesInput.value !== formInitial.notes) return true;
        return false;
    }

    function safeNavigate(url) {
        if (hasUnsavedChanges()) {
            const confirmed = window.confirm(
                "You have unsaved changes in your attendance form. Discard changes and proceed to the selected date?"
            );
            if (!confirmed) return;
        }
        window.location.href = url;
    }

    // Protect existing previous/next/today navigation links
    document.querySelectorAll('.nav-btn-prev, .nav-btn-next, .btn-today, .btn-today-mini').forEach(link => {
        link.addEventListener('click', function (e) {
            if (hasUnsavedChanges()) {
                const confirmed = window.confirm(
                    "You have unsaved changes in your attendance form. Discard changes and proceed?"
                );
                if (!confirmed) {
                    e.preventDefault();
                }
            }
        });
    });

    // -------------------------------------------------------------------------
    // 3. Interactive Date Picker Modal
    // -------------------------------------------------------------------------
    const pickerDataEl = document.getElementById('pickerDataContainer');
    const triggerBtn = document.getElementById('datePickerTrigger');
    const modalOverlay = document.getElementById('datePickerModalOverlay');
    const closeBtn = document.getElementById('closeDatePickerBtn');
    const cancelBtn = document.getElementById('pickerCancelBtn');
    const todayBtn = document.getElementById('pickerTodayBtn');
    const monthSelect = document.getElementById('pickerMonthSelect');
    const yearSelect = document.getElementById('pickerYearSelect');
    const prevMonthBtn = document.getElementById('pickerPrevMonthBtn');
    const nextMonthBtn = document.getElementById('pickerNextMonthBtn');
    const monthYearLabel = document.getElementById('pickerMonthYearLabel');
    const daysGrid = document.getElementById('pickerGridDays');

    if (!pickerDataEl || !triggerBtn || !modalOverlay) {
        return;
    }

    const MONTH_NAMES = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December"
    ];

    const targetDateStr = pickerDataEl.dataset.targetDate || '';
    const todayDateStr = pickerDataEl.dataset.todayDate || '';

    let recordedDatesSet = new Set();
    try {
        const rawRecorded = pickerDataEl.dataset.recordedDates;
        if (rawRecorded) {
            const parsed = JSON.parse(rawRecorded);
            if (Array.isArray(parsed)) {
                recordedDatesSet = new Set(parsed);
            }
        }
    } catch (err) {
        console.warn("Could not parse recorded dates:", err);
    }

    // Parse target date (selected date)
    const targetParts = targetDateStr.split('-').map(Number);
    const selectedYear = targetParts[0] || new Date().getFullYear();
    const selectedMonth = (targetParts[1] ? targetParts[1] - 1 : new Date().getMonth());
    const selectedDay = targetParts[2] || new Date().getDate();

    // Parse today date
    const todayParts = todayDateStr.split('-').map(Number);
    const todayYear = todayParts[0] || new Date().getFullYear();

    // Current navigation state in calendar picker
    let viewYear = selectedYear;
    let viewMonth = selectedMonth;

    // Populate Year Select dropdown (covers historical back to 2020 and future up to todayYear + 6)
    function populateYearSelect() {
        if (!yearSelect) return;
        yearSelect.innerHTML = '';
        const minYear = Math.min(2020, selectedYear - 5, todayYear - 5);
        const maxYear = Math.max(2032, selectedYear + 5, todayYear + 6);

        for (let y = minYear; y <= maxYear; y++) {
            const opt = document.createElement('option');
            opt.value = y;
            opt.textContent = y;
            if (y === viewYear) opt.selected = true;
            yearSelect.appendChild(opt);
        }
    }

    // Render calendar grid days
    function renderCalendar() {
        if (!daysGrid) return;
        daysGrid.innerHTML = '';

        // Synchronize dropdowns and header label
        if (monthSelect) monthSelect.value = viewMonth;
        if (yearSelect) yearSelect.value = viewYear;
        if (monthYearLabel) {
            monthYearLabel.textContent = `${MONTH_NAMES[viewMonth]} ${viewYear}`;
        }

        // Calculate days in current month
        // Day 0 of next month is the last day of current month
        const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();

        // Calculate weekday offset starting on Monday (Mon=0, Sun=6)
        const firstDayWeekday = new Date(viewYear, viewMonth, 1).getDay();
        const startOffset = (firstDayWeekday + 6) % 7;

        // Render empty offset cells
        for (let i = 0; i < startOffset; i++) {
            const emptyCell = document.createElement('div');
            emptyCell.className = 'picker-day-cell picker-day-empty';
            emptyCell.setAttribute('aria-hidden', 'true');
            daysGrid.appendChild(emptyCell);
        }

        // Render day cells
        for (let d = 1; d <= daysInMonth; d++) {
            const monthStr = String(viewMonth + 1).padStart(2, '0');
            const dayStr = String(d).padStart(2, '0');
            const cellDateStr = `${viewYear}-${monthStr}-${dayStr}`;

            const dayCell = document.createElement('button');
            dayCell.type = 'button';
            dayCell.className = 'picker-day-cell';
            dayCell.dataset.date = cellDateStr;
            dayCell.setAttribute('aria-label', `${d} ${MONTH_NAMES[viewMonth]} ${viewYear}`);

            // Weekday check (Sat=5, Sun=6 in Mon-based index)
            const cellDateObj = new Date(viewYear, viewMonth, d);
            const dayOfWeek = (cellDateObj.getDay() + 6) % 7;
            if (dayOfWeek === 5 || dayOfWeek === 6) {
                dayCell.classList.add('is-weekend');
            }

            // Highlight: Currently Selected Date
            if (cellDateStr === targetDateStr) {
                dayCell.classList.add('is-selected');
                dayCell.setAttribute('aria-current', 'date');
            }

            // Highlight: Today's Date
            if (cellDateStr === todayDateStr) {
                dayCell.classList.add('is-today');
                dayCell.title = "Today";
            }

            // Indicator: Future Date
            if (cellDateStr > todayDateStr) {
                dayCell.classList.add('is-future');
            }

            // Inner number
            const numSpan = document.createElement('span');
            numSpan.className = 'picker-day-num';
            numSpan.textContent = d;
            dayCell.appendChild(numSpan);

            // Attendance Record Indicator Dot
            if (recordedDatesSet.has(cellDateStr)) {
                dayCell.classList.add('has-record');
                const dot = document.createElement('span');
                dot.className = 'picker-record-dot';
                dot.title = "Attendance recorded";
                dayCell.appendChild(dot);
            }

            // Click listener: Select date and navigate
            dayCell.addEventListener('click', function () {
                const selected = this.dataset.date;
                if (selected) {
                    closeModal();
                    safeNavigate('/entry/' + selected + '/');
                }
            });

            daysGrid.appendChild(dayCell);
        }
    }

    function syncAndRender() {
        if (yearSelect) yearSelect.value = viewYear;
        if (monthSelect) monthSelect.value = viewMonth;
        renderCalendar();
    }

    function openModal() {
        viewYear = selectedYear;
        viewMonth = selectedMonth;
        populateYearSelect();
        renderCalendar();
        modalOverlay.style.display = 'flex';
        triggerBtn.setAttribute('aria-expanded', 'true');
        document.body.style.overflow = 'hidden'; // Prevent background scrolling
    }

    function closeModal() {
        modalOverlay.style.display = 'none';
        triggerBtn.setAttribute('aria-expanded', 'false');
        document.body.style.overflow = '';
    }

    // Event Listeners for Date Picker Controls
    triggerBtn.addEventListener('click', openModal);

    if (closeBtn) closeBtn.addEventListener('click', closeModal);
    if (cancelBtn) cancelBtn.addEventListener('click', closeModal);

    // Close when tapping modal overlay backdrop
    modalOverlay.addEventListener('click', function (e) {
        if (e.target === modalOverlay) {
            closeModal();
        }
    });

    // Close on Escape key
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && modalOverlay.style.display === 'flex') {
            closeModal();
        }
    });

    // Month Selector change
    if (monthSelect) {
        monthSelect.addEventListener('change', function () {
            viewMonth = parseInt(this.value, 10);
            renderCalendar();
        });
    }

    // Year Selector change
    if (yearSelect) {
        yearSelect.addEventListener('change', function () {
            viewYear = parseInt(this.value, 10);
            renderCalendar();
        });
    }

    // Previous Month button
    if (prevMonthBtn) {
        prevMonthBtn.addEventListener('click', function () {
            viewMonth--;
            if (viewMonth < 0) {
                viewMonth = 11;
                viewYear--;
            }
            populateYearSelect();
            syncAndRender();
        });
    }

    // Next Month button
    if (nextMonthBtn) {
        nextMonthBtn.addEventListener('click', function () {
            viewMonth++;
            if (viewMonth > 11) {
                viewMonth = 0;
                viewYear++;
            }
            populateYearSelect();
            syncAndRender();
        });
    }

    // Today Quick Action button inside modal
    if (todayBtn) {
        todayBtn.addEventListener('click', function () {
            closeModal();
            safeNavigate('/entry/' + todayDateStr + '/');
        });
    }

    // Initialize Year dropdown on page load
    populateYearSelect();
});
