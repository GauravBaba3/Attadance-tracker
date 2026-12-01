/**
 * Daily Attendance Entry interactive script:
 * - Dynamic form fields toggle based on attendance status (Present vs Leave categories vs Weekly Off)
 * - Historical Check-in / Check-out suggestion chips (explicit click replaces value; focus never overwrites)
 * - Default Logout confirmation modal (past dates or today when IST current time >= configured default)
 * - Interactive Month-Year-Date Picker Modal with fast jump, chevron nav, and indicators
 * - Unsaved form changes protection when navigating dates
 */

document.addEventListener('DOMContentLoaded', function () {
    const LEAVE_STATUSES = new Set(['company_leave', 'paid_leave', 'unpaid_leave']);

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
        } else if (LEAVE_STATUSES.has(val)) {
            if (presentFields) presentFields.style.display = 'none';
            if (leaveFields) leaveFields.style.display = 'block';
        } else {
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
    // 3. Historical Time Suggestions
    // -------------------------------------------------------------------------
    document.querySelectorAll('.time-suggestion-chip').forEach(chip => {
        chip.addEventListener('click', function () {
            const targetId = this.dataset.targetInput;
            const timeVal = this.dataset.time;
            const inputEl = targetId ? document.getElementById(targetId) : null;
            if (!inputEl || !timeVal) return;

            inputEl.value = timeVal;
            inputEl.dispatchEvent(new Event('input', { bubbles: true }));
            inputEl.dispatchEvent(new Event('change', { bubbles: true }));
            inputEl.focus();
        });
    });

    // -------------------------------------------------------------------------
    // 4. Default Logout Confirmation Dialog
    // -------------------------------------------------------------------------
    const pickerDataEl = document.getElementById('pickerDataContainer');
    const attendanceForm = document.getElementById('attendanceEntryForm');
    const applyDefaultLogoutInput = document.getElementById('id_apply_default_logout');
    const defaultLogoutOverlay = document.getElementById('defaultLogoutModalOverlay');
    const confirmDefaultLogoutBtn = document.getElementById('confirmDefaultLogoutBtn');
    const cancelDefaultLogoutBtn = document.getElementById('cancelDefaultLogoutBtn');
    const closeDefaultLogoutBtn = document.getElementById('closeDefaultLogoutBtn');

    function getCurrentKolkataHHMM() {
        try {
            const formatted = new Intl.DateTimeFormat('en-GB', {
                timeZone: 'Asia/Kolkata',
                hour: '2-digit',
                minute: '2-digit',
                hour12: false
            }).format(new Date());
            return formatted === '24:00' ? '00:00' : formatted;
        } catch (err) {
            const now = new Date();
            const hh = String(now.getHours()).padStart(2, '0');
            const mm = String(now.getMinutes()).padStart(2, '0');
            return `${hh}:${mm}`;
        }
    }

    function openDefaultLogoutModal() {
        if (!defaultLogoutOverlay) return;
        defaultLogoutOverlay.style.display = 'flex';
        document.body.style.overflow = 'hidden';
        if (confirmDefaultLogoutBtn) confirmDefaultLogoutBtn.focus();
    }

    function closeDefaultLogoutModal() {
        if (!defaultLogoutOverlay) return;
        defaultLogoutOverlay.style.display = 'none';
        document.body.style.overflow = '';
        if (applyDefaultLogoutInput) applyDefaultLogoutInput.value = '0';
    }

    if (attendanceForm && pickerDataEl && defaultLogoutOverlay) {
        const defaultLogoutEnabled = pickerDataEl.dataset.defaultLogoutEnabled === 'true';
        const defaultLogoutTime = pickerDataEl.dataset.defaultLogoutTime || '';
        const targetDateForLogout = pickerDataEl.dataset.targetDate || '';
        const todayDateForLogout = pickerDataEl.dataset.todayDate || '';

        attendanceForm.addEventListener('submit', function (e) {
            if (!defaultLogoutEnabled || !defaultLogoutTime) return;
            if (applyDefaultLogoutInput && applyDefaultLogoutInput.value === '1') return;

            const isPresent = statusSelect && statusSelect.value === 'present';
            const hasCheckIn = checkInInput && checkInInput.value.trim() !== '';
            const missingCheckOut = checkOutInput && checkOutInput.value.trim() === '';

            if (!isPresent || !hasCheckIn || !missingCheckOut) return;

            const isPastDate = targetDateForLogout && todayDateForLogout && targetDateForLogout < todayDateForLogout;
            const isTodayEligible = (
                targetDateForLogout === todayDateForLogout
                && getCurrentKolkataHHMM() >= defaultLogoutTime
            );

            if (isPastDate || isTodayEligible) {
                e.preventDefault();
                openDefaultLogoutModal();
            }
        });

        if (confirmDefaultLogoutBtn) {
            confirmDefaultLogoutBtn.addEventListener('click', function () {
                if (applyDefaultLogoutInput) {
                    applyDefaultLogoutInput.value = '1';
                }
                defaultLogoutOverlay.style.display = 'none';
                document.body.style.overflow = '';
                attendanceForm.submit();
            });
        }

        if (cancelDefaultLogoutBtn) {
            cancelDefaultLogoutBtn.addEventListener('click', closeDefaultLogoutModal);
        }
        if (closeDefaultLogoutBtn) {
            closeDefaultLogoutBtn.addEventListener('click', closeDefaultLogoutModal);
        }
        defaultLogoutOverlay.addEventListener('click', function (e) {
            if (e.target === defaultLogoutOverlay) {
                closeDefaultLogoutModal();
            }
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && defaultLogoutOverlay.style.display === 'flex') {
                closeDefaultLogoutModal();
            }
        });
    }

    // -------------------------------------------------------------------------
    // 5. Interactive Date Picker Modal
    // -------------------------------------------------------------------------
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

    const targetParts = targetDateStr.split('-').map(Number);
    const selectedYear = targetParts[0] || new Date().getFullYear();
    const selectedMonth = (targetParts[1] ? targetParts[1] - 1 : new Date().getMonth());

    const todayParts = todayDateStr.split('-').map(Number);
    const todayYear = todayParts[0] || new Date().getFullYear();

    let viewYear = selectedYear;
    let viewMonth = selectedMonth;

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

    function renderCalendar() {
        if (!daysGrid) return;
        daysGrid.innerHTML = '';

        if (monthSelect) monthSelect.value = viewMonth;
        if (yearSelect) yearSelect.value = viewYear;
        if (monthYearLabel) {
            monthYearLabel.textContent = `${MONTH_NAMES[viewMonth]} ${viewYear}`;
        }

        const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
        const firstDayWeekday = new Date(viewYear, viewMonth, 1).getDay();
        const startOffset = (firstDayWeekday + 6) % 7;

        for (let i = 0; i < startOffset; i++) {
            const emptyCell = document.createElement('div');
            emptyCell.className = 'picker-day-cell picker-day-empty';
            emptyCell.setAttribute('aria-hidden', 'true');
            daysGrid.appendChild(emptyCell);
        }

        for (let d = 1; d <= daysInMonth; d++) {
            const monthStr = String(viewMonth + 1).padStart(2, '0');
            const dayStr = String(d).padStart(2, '0');
            const cellDateStr = `${viewYear}-${monthStr}-${dayStr}`;

            const dayCell = document.createElement('button');
            dayCell.type = 'button';
            dayCell.className = 'picker-day-cell';
            dayCell.dataset.date = cellDateStr;
            dayCell.setAttribute('aria-label', `${d} ${MONTH_NAMES[viewMonth]} ${viewYear}`);

            const cellDateObj = new Date(viewYear, viewMonth, d);
            const dayOfWeek = (cellDateObj.getDay() + 6) % 7;
            if (dayOfWeek === 5 || dayOfWeek === 6) {
                dayCell.classList.add('is-weekend');
            }

            if (cellDateStr === targetDateStr) {
                dayCell.classList.add('is-selected');
                dayCell.setAttribute('aria-current', 'date');
            }

            if (cellDateStr === todayDateStr) {
                dayCell.classList.add('is-today');
                dayCell.title = "Today";
            }

            if (cellDateStr > todayDateStr) {
                dayCell.classList.add('is-future');
            }

            const numSpan = document.createElement('span');
            numSpan.className = 'picker-day-num';
            numSpan.textContent = d;
            dayCell.appendChild(numSpan);

            if (recordedDatesSet.has(cellDateStr)) {
                dayCell.classList.add('has-record');
                const dot = document.createElement('span');
                dot.className = 'picker-record-dot';
                dot.title = "Attendance recorded";
                dayCell.appendChild(dot);
            }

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
        document.body.style.overflow = 'hidden';
    }

    function closeModal() {
        modalOverlay.style.display = 'none';
        triggerBtn.setAttribute('aria-expanded', 'false');
        document.body.style.overflow = '';
    }

    triggerBtn.addEventListener('click', openModal);
    if (closeBtn) closeBtn.addEventListener('click', closeModal);
    if (cancelBtn) cancelBtn.addEventListener('click', closeModal);

    modalOverlay.addEventListener('click', function (e) {
        if (e.target === modalOverlay) {
            closeModal();
        }
    });

    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && modalOverlay.style.display === 'flex') {
            closeModal();
        }
    });

    if (monthSelect) {
        monthSelect.addEventListener('change', function () {
            viewMonth = parseInt(this.value, 10);
            renderCalendar();
        });
    }

    if (yearSelect) {
        yearSelect.addEventListener('change', function () {
            viewYear = parseInt(this.value, 10);
            renderCalendar();
        });
    }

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

    if (todayBtn) {
        todayBtn.addEventListener('click', function () {
            closeModal();
            safeNavigate('/entry/' + todayDateStr + '/');
        });
    }

    populateYearSelect();
});
