/* Additive presentation helpers for the premium workspace UI. */
(() => {
    const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'];
    let weekEntries = [];
    let weekSlots = [];
    let selectedWeekday = Math.min(Math.max(new Date().getDay() - 1, 0), 4);

    function setCurrentDate() {
        const date = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'short', day: 'numeric' }).format(new Date());
        document.querySelectorAll('[data-current-date]').forEach(el => { el.textContent = date; });
    }

    function animateValue(el) {
        if (!el || el.dataset.counterAnimating) return;
        const parsed = el.textContent.trim().match(/^(-?\d+(?:\.\d+)?)(%)?$/);
        if (!parsed) return;
        const target = Number(parsed[1]);
        const suffix = parsed[2] || '';
        const precision = (parsed[1].split('.')[1] || '').length;
        const start = Number(el.dataset.counterValue ?? 0);
        el.dataset.counterValue = String(target);
        if (start === target) return;
        const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (reduceMotion) { el.textContent = `${target.toFixed(precision)}${suffix}`; return; }
        el.dataset.counterAnimating = 'true';
        const began = performance.now();
        const duration = 620;
        const frame = now => {
            const progress = Math.min((now - began) / duration, 1);
            const eased = 1 - Math.pow(1 - progress, 3);
            const value = start + (target - start) * eased;
            el.textContent = `${precision ? value.toFixed(precision) : Math.round(value)}${suffix}`;
            if (progress < 1) requestAnimationFrame(frame);
            else {
                el.textContent = `${target.toFixed(precision)}${suffix}`;
                el.classList.add('counted');
                delete el.dataset.counterAnimating;
            }
        };
        requestAnimationFrame(frame);
    }

    function initCounterObserver() {
        document.querySelectorAll('.stat-value').forEach(el => {
            const initial = el.textContent.trim().match(/^(-?\d+(?:\.\d+)?)(%)?$/);
            if (initial) el.dataset.counterValue = initial[1];
        });
        const observer = new MutationObserver(records => {
            records.forEach(record => {
                const el = record.target.nodeType === Node.ELEMENT_NODE
                    ? record.target.closest('.stat-value')
                    : record.target.parentElement?.closest('.stat-value');
                if (el && !el.dataset.counterAnimating) animateValue(el);
            });
        });
        observer.observe(document.body, { subtree: true, childList: true, characterData: true });
    }

    function initWorkspaceSearch() {
        document.querySelectorAll('.workspace-search').forEach(input => {
            input.addEventListener('input', () => {
                const query = input.value.trim().toLocaleLowerCase();
                const root = input.closest('.app-layout')?.querySelector('.main-content') || document.querySelector('.main-content');
                if (!root) return;
                const activeSection = [...root.querySelectorAll('.section')].find(section => getComputedStyle(section).display !== 'none');
                const scope = activeSection || root;
                scope.querySelectorAll('.data-table tbody tr').forEach(row => {
                    row.hidden = Boolean(query) && !row.textContent.toLocaleLowerCase().includes(query);
                });
                scope.querySelectorAll('.notification-card, .space-card').forEach(card => {
                    card.hidden = Boolean(query) && !card.textContent.toLocaleLowerCase().includes(query);
                });
                const value = input.value;
                input.setAttribute('aria-label', value ? `Search this page for ${value}` : 'Search this page');
            });
        });
    }

    function renderWeekday(index) {
        selectedWeekday = index;
        const tabs = document.getElementById('overview-week-tabs');
        const content = document.getElementById('overview-week-content');
        if (!tabs || !content) return;
        tabs.innerHTML = weekdays.map((day, i) => `<button class="week-tab${i === index ? ' active' : ''}" type="button" role="tab" aria-selected="${i === index}" data-weekday="${i}">${day.slice(0, 3)}</button>`).join('');
        tabs.querySelectorAll('[data-weekday]').forEach(button => button.addEventListener('click', () => renderWeekday(Number(button.dataset.weekday))));

        const daily = weekEntries.filter(entry => Number(entry.day_of_week) === index);
        if (!daily.length) {
            content.innerHTML = '<div class="week-empty"><span>✦</span><p>No classes scheduled for this day in the latest timetable.</p></div>';
            renderUpcomingClasses();
            return;
        }
        const ordered = daily.slice().sort((a, b) => String(a.start_time).localeCompare(String(b.start_time)));
        content.innerHTML = ordered.map((entry, i) => {
            const slot = weekSlots.find(item => Number(item.id) === Number(entry.timeslot_id));
            const start = entry.start_time || slot?.start_time || '';
            const end = entry.end_time || slot?.end_time || '';
            const color = i % 3 === 1 ? 'violet' : i % 3 === 2 ? 'amber' : 'cyan';
            return `<article class="week-class ${color}"><div class="week-class-time">${htmlText(start)}<span>${htmlText(end)}</span></div><div class="week-class-detail"><strong>${htmlText(entry.subject_code || entry.subject_name || 'Class')}</strong><span>${htmlText(entry.subject_name || '')}</span><small>${htmlText(entry.classroom_name || 'Room not assigned')} · ${htmlText(entry.faculty_name || 'Faculty not assigned')}</small></div><span class="week-class-mark" aria-hidden="true"></span></article>`;
        }).join('');
        renderUpcomingClasses();
    }

    function renderUpcomingClasses() {
        const el = document.getElementById('overview-upcoming-classes');
        if (!el) return;
        const today = new Date().getDay() - 1;
        if (today < 0 || today > 4) {
            el.innerHTML = '<div class="week-empty"><p>No weekday classes are scheduled today.</p></div>';
            return;
        }
        const todayEntries = weekEntries.filter(entry => Number(entry.day_of_week) === today).slice().sort((a, b) => String(a.start_time).localeCompare(String(b.start_time)));
        if (!todayEntries.length) {
            el.innerHTML = '<div class="week-empty"><p>No classes scheduled for today in the latest timetable.</p></div>';
            return;
        }
        const now = new Date().toTimeString().slice(0, 5);
        el.innerHTML = `<div class="upcoming-list">${todayEntries.map(entry => {
            const slot = weekSlots.find(item => Number(item.id) === Number(entry.timeslot_id));
            const start = entry.start_time || slot?.start_time || '';
            const end = entry.end_time || slot?.end_time || '';
            const status = start <= now && now < end ? 'In progress' : start > now ? 'Upcoming' : 'Completed';
            return `<article class="upcoming-class"><span class="upcoming-class-time">${htmlText(start)}</span><div><strong>${htmlText(entry.subject_code || entry.subject_name || 'Class')}</strong><small>${htmlText(entry.classroom_name || 'Room not assigned')} · ${htmlText(entry.faculty_name || 'Faculty not assigned')}</small></div><span class="upcoming-status ${status === 'In progress' ? 'is-live' : ''}">${status}</span></article>`;
        }).join('')}</div>`;
    }

    async function loadRecentNotifications() {
        const el = document.getElementById('overview-recent-notifications');
        if (!el || typeof API === 'undefined') return;
        const rows = await API.get('/api/notifications');
        if (!Array.isArray(rows)) {
            el.innerHTML = '<p class="text-muted">Notifications could not be loaded right now.</p>';
            return;
        }
        if (!rows.length) {
            el.innerHTML = '<div class="week-empty"><p>No campus notifications yet.</p></div>';
            return;
        }
        el.innerHTML = `<div class="recent-notification-list">${rows.slice(0, 5).map(row => {
            const stamp = row.created_at ? new Date(row.created_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : '';
            return `<article class="recent-notification"><span class="notification-pulse" aria-hidden="true"></span><div><strong>${htmlText(row.message || 'Campus update')}</strong><small>${htmlText(stamp)}${row.user_type ? ` · ${htmlText(row.user_type)}` : ''}</small></div></article>`;
        }).join('')}</div>`;
    }

    async function loadOverviewWeek() {
        const content = document.getElementById('overview-week-content');
        if (!content || typeof API === 'undefined') return;
        content.innerHTML = '<p class="text-muted">Loading the latest timetable...</p>';
        const [entries, slots] = await Promise.all([API.get('/api/timetable'), API.get('/api/timeslots')]);
        if (!Array.isArray(entries) || !Array.isArray(slots)) {
            content.innerHTML = '<p class="text-muted">The timetable could not be loaded right now.</p>';
            const upcoming = document.getElementById('overview-upcoming-classes');
            if (upcoming) upcoming.innerHTML = '<p class="text-muted">The timetable could not be loaded right now.</p>';
            return;
        }
        weekEntries = entries;
        weekSlots = slots;
        renderWeekday(selectedWeekday);
    }

    async function loadStudentCount() {
        const target = document.getElementById('stat-students');
        if (!target || typeof API === 'undefined') return;
        const students = await API.get('/api/students');
        if (Array.isArray(students)) target.textContent = String(students.length);
    }

    async function loadRoomAverage() {
        const availableTarget = document.getElementById('stat-available-classrooms');
        let root = document.getElementById('overview-room-donut');
        let label = document.getElementById('overview-room-average');
        if (!root) {
            const chart = document.getElementById('room-util-chart');
            chart?.closest('.chart-block')?.insertAdjacentHTML('beforebegin', '<div class="utilization-summary"><div class="utilization-donut" id="overview-room-donut" role="img" aria-label="Average classroom utilization"><span id="overview-room-average">--%</span></div><div><strong>Average room utilization</strong><p>Across active classrooms in the latest schedule</p></div></div>');
            root = document.getElementById('overview-room-donut');
            label = document.getElementById('overview-room-average');
        }
        if ((!root && !availableTarget) || typeof API === 'undefined') return;
        const [rooms, classrooms] = await Promise.all([API.get('/api/analytics/room-utilization'), API.get('/api/classrooms')]);
        const activeIds = Array.isArray(classrooms)
            ? new Set(classrooms.filter(room => Number(room.is_active ?? 1) !== 0).map(room => Number(room.id)))
            : null;
        const activeRooms = Array.isArray(rooms) && activeIds ? rooms.filter(room => activeIds.has(Number(room.id))) : rooms;
        if (Array.isArray(activeRooms) && availableTarget) {
            availableTarget.textContent = String(activeRooms.filter(room => Number(room.used_slots || 0) < Number(room.total_slots || 0)).length);
        }
        if (!Array.isArray(activeRooms) || !activeRooms.length) {
            root?.style.setProperty('--room-use', '0%');
            if (label) label.textContent = '--%';
            return;
        }
        const used = activeRooms.reduce((sum, room) => sum + Number(room.used_slots || 0), 0);
        const total = activeRooms.reduce((sum, room) => sum + Number(room.total_slots || 0), 0);
        const average = total ? Math.round(used / total * 100) : 0;
        root.style.setProperty('--room-use', `${average}%`);
        if (label) label.textContent = `${average}%`;
        root.setAttribute('aria-label', `Average classroom utilization: ${average}%`);
    }

    async function loadFacultyMetrics() {
        const cards = document.getElementById('faculty-schedule-metrics');
        if (!cards || typeof API === 'undefined') return;
        const entries = await API.get('/api/timetable');
        if (!Array.isArray(entries)) return;
        const values = {
            classes: entries.length,
            days: new Set(entries.map(entry => Number(entry.day_of_week))).size,
            rooms: new Set(entries.map(entry => entry.classroom_name).filter(Boolean)).size,
        };
        Object.entries(values).forEach(([key, value]) => {
            const target = cards.querySelector(`[data-faculty-metric="${key}"]`);
            if (target) target.textContent = String(value);
        });
    }

    function enhanceTimetableGrids() {
        document.querySelectorAll('.timetable-grid:not([data-layout-ready])').forEach(grid => {
            grid.dataset.layoutReady = 'true';
            grid.setAttribute('role', 'grid');
            const tools = document.createElement('div');
            tools.className = 'timetable-view-tools';
            tools.innerHTML = '<div class="timetable-view-mode" aria-label="Timetable view"><button type="button" data-view="weekly" aria-pressed="true">Weekly view</button><button type="button" data-view="daily" aria-pressed="false">Daily view</button></div><div class="timetable-day-tabs" role="group" aria-label="Select a day" hidden></div>';
            grid.parentElement.insertBefore(tools, grid);
            const dayTabs = tools.querySelector('.timetable-day-tabs');
            dayTabs.innerHTML = weekdays.map((day, index) => `<button type="button" data-day="${index}" aria-pressed="${index === selectedWeekday}">${day.slice(0, 3)}</button>`).join('');
            let mode = 'weekly';
            let day = selectedWeekday;
            const setView = () => {
                grid.classList.toggle('is-daily', mode === 'daily');
                grid.style.gridTemplateColumns = mode === 'daily' ? '92px minmax(0,1fr)' : '';
                [...grid.children].forEach((cell, position) => {
                    const column = position % 6;
                    cell.hidden = mode === 'daily' && column !== 0 && column !== day + 1;
                });
                tools.querySelectorAll('[data-view]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.view === mode)));
                dayTabs.hidden = mode !== 'daily';
                dayTabs.querySelectorAll('[data-day]').forEach(button => button.setAttribute('aria-pressed', String(Number(button.dataset.day) === day)));
            };
            tools.querySelectorAll('[data-view]').forEach(button => button.addEventListener('click', () => { mode = button.dataset.view; setView(); }));
            dayTabs.querySelectorAll('[data-day]').forEach(button => button.addEventListener('click', () => { day = Number(button.dataset.day); selectedWeekday = day; setView(); }));
            setView();
        });
    }

    function initLayoutMotion() {
        const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        let revealObserver = null;
        if (!reduced && 'IntersectionObserver' in window) {
            document.documentElement.classList.add('motion-ready');
            revealObserver = new IntersectionObserver(items => {
                items.forEach(item => {
                    if (!item.isIntersecting) return;
                    item.target.classList.add('is-revealed');
                    revealObserver.unobserve(item.target);
                });
            }, { threshold: 0.08, rootMargin: '0px 0px -24px 0px' });
            document.querySelectorAll('.panel, .stat-card, .space-card').forEach(el => {
                el.classList.add('scroll-reveal');
                revealObserver.observe(el);
            });
        }

        const scanLoading = root => {
            root.querySelectorAll('*').forEach(el => {
                if (el.children.length) return;
                const loading = /^loading(?:\s|\.|…|$)/i.test(el.textContent.trim());
                el.classList.toggle('is-skeleton', loading);
                if (loading) el.setAttribute('aria-busy', 'true');
                else el.removeAttribute('aria-busy');
            });
        };
        let scanQueued = false;
        const scheduleScan = () => {
            if (scanQueued) return;
            scanQueued = true;
            requestAnimationFrame(() => {
                scanQueued = false;
                enhanceTimetableGrids();
                scanLoading(document.body);
                if (!reduced && 'IntersectionObserver' in window) {
                    document.querySelectorAll('.panel:not(.scroll-reveal), .stat-card:not(.scroll-reveal), .space-card:not(.scroll-reveal)').forEach(el => {
                        el.classList.add('scroll-reveal');
                        revealObserver.observe(el);
                    });
                }
            });
        };
        const contentObserver = new MutationObserver(scheduleScan);
        contentObserver.observe(document.body, { subtree: true, childList: true, characterData: true });
        scheduleScan();
    }

    window.loadOverviewWeek = loadOverviewWeek;
    document.addEventListener('DOMContentLoaded', () => {
        setCurrentDate();
        initCounterObserver();
        initWorkspaceSearch();
        loadOverviewWeek();
        loadRecentNotifications();
        loadStudentCount();
        loadRoomAverage();
        loadFacultyMetrics();
        initLayoutMotion();
    });
})();
