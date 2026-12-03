/**
 * Analytics page charts using Chart.js:
 * 1. Daily Working Hours Bar Chart with 9h 15m target threshold line
 * 2. Weekly Average Bar Chart with 9h 15m target threshold line
 */

// Saturday Schedule Modal Handlers
window.openSaturdayModal = function (dateStr, dateDisplay, currentType) {
    const overlay = document.getElementById('saturdayModalOverlay');
    const titleEl = document.getElementById('satModalDateTitle');
    const inputEl = document.getElementById('satModalDateInput');

    if (!overlay || !titleEl || !inputEl) return;

    titleEl.textContent = dateDisplay || 'Saturday Schedule';
    inputEl.value = dateStr;

    // Highlight current type if matching
    const workingBtn = overlay.querySelector('.btn-sat-working-action');
    const offBtn = overlay.querySelector('.btn-sat-off-action');
    if (workingBtn && offBtn) {
        workingBtn.style.outline = currentType === 'working' ? '2px solid var(--green)' : 'none';
        offBtn.style.outline = currentType === 'off' ? '2px solid var(--grey)' : 'none';
    }

    overlay.style.display = 'flex';
};

window.closeSaturdayModal = function () {
    const overlay = document.getElementById('saturdayModalOverlay');
    if (overlay) {
        overlay.style.display = 'none';
    }
};

// Close modal on escape key or clicking outside
document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
        window.closeSaturdayModal();
    }
});

document.addEventListener('click', function (e) {
    const overlay = document.getElementById('saturdayModalOverlay');
    if (overlay && e.target === overlay) {
        window.closeSaturdayModal();
    }
});

document.addEventListener('DOMContentLoaded', function () {
    const container = document.getElementById('chartDataContainer');
    if (!container || typeof Chart === 'undefined') {
        console.warn('Chart data container or Chart.js not available.');
        return;
    }

    const isMobile = window.innerWidth < 640;

    // Helper: format decimal hours to "XXh YYm"
    function formatHoursMinutes(val) {
        if (val === null || val === undefined || isNaN(val)) return '00h 00m';
        const totalMinutes = Math.round(val * 60);
        const hours = Math.floor(Math.abs(totalMinutes) / 60);
        const mins = Math.abs(totalMinutes) % 60;
        const sign = totalMinutes < 0 ? '-' : '';
        const pad = (n) => (n < 10 ? '0' + n : n);
        return `${sign}${pad(hours)}h ${pad(mins)}m`;
    }

    const parsedTargetHours = parseFloat(container.dataset.targetHours || '9.25');
    const targetHours = (!isNaN(parsedTargetHours) && parsedTargetHours > 0) ? parsedTargetHours : 9.25;
    const targetFormatted = container.dataset.targetFormatted || formatHoursMinutes(targetHours);

    // Target threshold plugin: draws horizontal line at configured daily target
    const targetLinePlugin = {
        id: 'targetLine',
        afterDraw: (chart) => {
            const ctx = chart.ctx;
            const yAxis = chart.scales.y;
            const xAxis = chart.scales.x;
            const targetVal = targetHours;

            if (!yAxis) return;
            const yPos = yAxis.getPixelForValue(targetVal);

            ctx.save();
            ctx.beginPath();
            ctx.setLineDash([5, 5]);
            ctx.strokeStyle = '#dc2626'; // Red dashed line
            ctx.lineWidth = 2;
            ctx.moveTo(xAxis.left, yPos);
            ctx.lineTo(xAxis.right, yPos);
            ctx.stroke();

            // Label
            ctx.fillStyle = '#dc2626';
            ctx.font = 'bold 11px -apple-system, BlinkMacSystemFont, sans-serif';
            ctx.textAlign = 'right';
            ctx.fillText(`Target: ${targetFormatted}`, xAxis.right - 5, yPos - 5);
            ctx.restore();
        }
    };

    // 1. Daily Chart
    try {
        const dailyLabels = JSON.parse(container.dataset.dailyLabels || '[]');
        const dailyValues = JSON.parse(container.dataset.dailyValues || '[]');
        const dailyColors = JSON.parse(container.dataset.dailyColors || '[]');

        const dailyCanvas = document.getElementById('dailyHoursChart');
        if (dailyCanvas && dailyLabels.length > 0) {
            new Chart(dailyCanvas, {
                type: 'bar',
                data: {
                    labels: dailyLabels,
                    datasets: [{
                        label: 'Working Hours',
                        data: dailyValues,
                        backgroundColor: dailyColors,
                        borderRadius: 4,
                        borderSkipped: false,
                        maxBarThickness: 24,
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            callbacks: {
                                label: function (context) {
                                    return 'Worked: ' + formatHoursMinutes(context.parsed.y);
                                }
                            }
                        }
                    },
                    scales: {
                        x: {
                            grid: { display: false },
                            ticks: {
                                font: { size: isMobile ? 8 : 10 },
                                maxRotation: isMobile ? 45 : 0,
                                autoSkip: true,
                                maxTicksLimit: isMobile ? 8 : 16,
                            }
                        },
                        y: {
                            min: 0,
                            suggestedMax: 11,
                            ticks: {
                                stepSize: 2,
                                font: { size: isMobile ? 9 : 10 },
                                callback: function (val) {
                                    return val + 'h';
                                }
                            },
                            grid: { color: '#f1f5f9' }
                        }
                    }
                },
                plugins: [targetLinePlugin]
            });
        }
    } catch (e) {
        console.error('Error rendering daily chart:', e);
    }

    // 2. Weekly Chart
    try {
        const weeklyLabels = JSON.parse(container.dataset.weeklyLabels || '[]');
        const weeklyValues = JSON.parse(container.dataset.weeklyValues || '[]');
        const weeklyColors = JSON.parse(container.dataset.weeklyColors || '[]');

        const weeklyCanvas = document.getElementById('weeklyAverageChart');
        if (weeklyCanvas && weeklyLabels.length > 0) {
            new Chart(weeklyCanvas, {
                type: 'bar',
                data: {
                    labels: weeklyLabels,
                    datasets: [{
                        label: 'Weekly Average Hours',
                        data: weeklyValues,
                        backgroundColor: weeklyColors,
                        borderRadius: 6,
                        maxBarThickness: 40,
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            callbacks: {
                                label: function (context) {
                                    return 'Daily Avg: ' + formatHoursMinutes(context.parsed.y);
                                }
                            }
                        }
                    },
                    scales: {
                        x: {
                            grid: { display: false },
                            ticks: { font: { size: isMobile ? 10 : 12, weight: '600' } }
                        },
                        y: {
                            min: 0,
                            suggestedMax: 11,
                            ticks: {
                                stepSize: 2,
                                font: { size: isMobile ? 9 : 10 },
                                callback: function (val) {
                                    return val + 'h';
                                }
                            },
                            grid: { color: '#f1f5f9' }
                        }
                    }
                },
                plugins: [targetLinePlugin]
            });
        }
    } catch (e) {
        console.error('Error rendering weekly chart:', e);
    }
});
