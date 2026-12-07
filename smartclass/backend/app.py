
"""
Smart Classroom Timetable Scheduler - Flask Application
Main application with REST API endpoints and template rendering.
"""
import os
import sqlite3
import json
import urllib.request
from datetime import date, datetime, timedelta
from functools import wraps
from flask import Flask, request, jsonify, render_template, session, redirect, url_for, g, Response

from ML.pipeline import SchedulingPipeline

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'smart-scheduler-secret-2025')

DB_PATH = os.path.abspath(os.environ.get(
    'DATABASE_PATH', os.path.join(os.path.dirname(__file__), '..', 'database', 'scheduler.db')
))


# ─── Database Helpers ────────────────────────────────────────────────

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def dict_row(row):
    return dict(row) if row else None


def dict_rows(rows):
    return [dict(r) for r in rows]


def get_json_data():
    """Safely parse JSON request bodies."""
    return request.get_json(silent=True) or {}


def init_db():
    """Initialize database from schema and seed files."""
    db = sqlite3.connect(DB_PATH)
    schema_path = os.path.join(os.path.dirname(__file__), '..', 'database', 'schema.sql')
    seed_path = os.path.join(os.path.dirname(__file__), '..', 'database', 'seed_data.sql')

    with open(schema_path) as f:
        db.executescript(f.read())

    check = db.execute("SELECT COUNT(*) FROM departments").fetchone()[0]
    if check == 0:
        with open(seed_path) as f:
            db.executescript(f.read())
        print("[DB] Seed data loaded.")

    _ensure_default_users(db)
    _ensure_student_roster(db)
    _migrate_academic_features(db)

    db.close()
    print("[DB] Database initialized.")


def _ensure_default_users(db):
    """Ensure demo logins exist for each portal."""
    demo_users = [
        ('admin', 'admin123', 'admin', None),
        ('faculty1', 'faculty123', 'faculty', 1),
        ('faculty2', 'faculty123', 'faculty', 2),
        ('faculty3', 'faculty123', 'faculty', 3),
        ('faculty4', 'faculty123', 'faculty', 4),
        ('faculty5', 'faculty123', 'faculty', 5),
        ('faculty6', 'faculty123', 'faculty', 6),
        ('faculty7', 'faculty123', 'faculty', 7),
        ('student1', 'student123', 'student', 1),
        ('student2', 'student123', 'student', 2),
        ('student3', 'student123', 'student', 3),
    ]
    for username, password, role, linked_id in demo_users:
        db.execute(
            """
            INSERT OR IGNORE INTO users (username, password_hash, role, linked_id)
            VALUES (?, ?, ?, ?)
            """,
            (username, password, role, linked_id),
        )
    db.commit()


def _ensure_student_roster(db):
    """Populate a stable demo roster for semesters that do not have student names yet."""
    semesters = db.execute("""
        SELECT s.id, s.student_count, c.code AS course_code, s.semester_number
        FROM semesters s
        JOIN courses c ON s.course_id = c.id
    """).fetchall()
    for semester in semesters:
        prefix = f"{semester[2]}{semester[3]}"
        target = semester[1] or 0
        count = db.execute("SELECT COUNT(*) FROM students WHERE semester_id=?", (semester[0],)).fetchone()[0]
        number = 1
        while count < target:
            student_number = f'{prefix}-{number:03d}'
            cur = db.execute("INSERT OR IGNORE INTO students (semester_id, student_number, name) VALUES (?, ?, ?)",
                             (semester[0], student_number, f'Student {number:03d}'))
            count += cur.rowcount
            number += 1
    db.commit()


def _migrate_academic_features(db):
    """Additive SQLite migration for academic services and demo student identities."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(users)")}
    if 'student_id' not in columns:
        db.execute("ALTER TABLE users ADD COLUMN student_id INTEGER")
    users = db.execute("SELECT id, username, linked_id, student_id FROM users WHERE role='student' ORDER BY id").fetchall()
    for user in users:
        if user[2] is None:
            continue
        roster = db.execute("SELECT id, student_number FROM students WHERE semester_id=? ORDER BY id", (user[2],)).fetchall()
        match = next((row for row in roster if row[1] == user[1]), None)
        if not match and user[1] in ('student1', 'student2', 'student3'):
            match = roster[0] if roster else None
        if not match and user[3]:
            match = next((row for row in roster if row[0] == user[3]), None)
        if not match:
            assigned = {row[0] for row in db.execute("SELECT student_id FROM users WHERE role='student' AND student_id IS NOT NULL AND id<>?", (user[0],)).fetchall()}
            match = next((row for row in roster if row[0] not in assigned), None)
        if match:
            db.execute("UPDATE users SET student_id=? WHERE id=?", (match[0], user[0]))
    db.commit()


# ─── Auth Decorator ──────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            if request.is_json:
                return jsonify({'error': 'Authentication required'}), 401
            return redirect(url_for('login_page'))
        return f(*args, **kwargs)
    return decorated


def roles_required(*allowed_roles):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if 'user_id' not in session:
                if request.is_json:
                    return jsonify({'error': 'Authentication required'}), 401
                return redirect(url_for('login_page'))

            if session.get('role') not in allowed_roles:
                if request.path.startswith('/api/'):
                    return jsonify({'error': 'Forbidden'}), 403
                if session.get('role') == 'faculty':
                    return redirect(url_for('faculty_page'))
                if session.get('role') == 'student':
                    return redirect(url_for('student_page'))
                return redirect(url_for('dashboard_page'))
            return f(*args, **kwargs)
        return decorated
    return decorator


# ─── Page Routes ─────────────────────────────────────────────────────

@app.route('/')
def index():
    if 'user_id' in session:
        role = session.get('role', 'admin')
        if role == 'faculty':
            return redirect(url_for('faculty_page'))
        elif role == 'student':
            return redirect(url_for('student_page'))
        return redirect(url_for('dashboard_page'))
    return redirect(url_for('login_page'))


@app.route('/login')
def login_page():
    return render_template('login.html')


@app.route('/dashboard')
@roles_required('admin')
def dashboard_page():
    return render_template('dashboard.html', current_user={
        'id': session.get('user_id'),
        'username': session.get('username'),
        'role': session.get('role'),
    })


@app.route('/faculty-view')
@roles_required('faculty')
def faculty_page():
    return render_template('faculty.html', current_user={
        'id': session.get('user_id'),
        'username': session.get('username'),
        'role': session.get('role'),
        'linked_id': session.get('linked_id'),
    })


@app.route('/student-view')
@roles_required('student')
def student_page():
    return render_template('student.html', current_user={
        'id': session.get('user_id'),
        'username': session.get('username'),
        'role': session.get('role'),
        'linked_id': session.get('linked_id'),
    })


@app.route('/campus')
@roles_required('admin', 'faculty', 'student')
def campus_page():
    return render_template('campus.html', current_user={
        'username': session.get('username'),
        'role': session.get('role'),
    })


@app.route('/api/smartbuddy/chat', methods=['GET', 'POST', 'DELETE'])
@roles_required('admin', 'faculty', 'student')
def smartbuddy_chat():
    """Authenticated, role-scoped assistant API backed by existing chat tables."""
    db = get_db()
    user_id = session['user_id']
    if request.method == 'DELETE':
        db.execute("DELETE FROM chatbot_conversations WHERE user_id=?", (user_id,))
        db.commit()
        return jsonify({'status': 'cleared'})

    conversation = db.execute(
        "SELECT id FROM chatbot_conversations WHERE user_id=? ORDER BY id DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    if not conversation:
        cur = db.execute("INSERT INTO chatbot_conversations(user_id) VALUES(?)", (user_id,))
        conversation = {'id': cur.lastrowid}
        db.commit()

    if request.method == 'GET':
        messages = db.execute(
            "SELECT role,message,created_at FROM chatbot_messages WHERE conversation_id=? ORDER BY id",
            (conversation['id'],),
        ).fetchall()
        return jsonify({
            'role': session.get('role'),
            'username': session.get('username'),
            'messages': dict_rows(messages),
        })

    prompt = (get_json_data().get('message') or '').strip()
    if not prompt or len(prompt) > 1000:
        return jsonify({'error': 'Enter a message up to 1000 characters'}), 400

    db.execute("INSERT INTO chatbot_messages(conversation_id,role,message) VALUES(?,'user',?)",
               (conversation['id'], prompt))
    answer, safe_context = _smartbuddy_answer(db, session.get('role'), prompt)
    api_key = os.environ.get('LLM_API_KEY')
    endpoint = os.environ.get('LLM_API_URL')
    if api_key and endpoint and safe_context:
        try:
            payload = json.dumps({
                'model': os.environ.get('LLM_MODEL', 'gpt-4o-mini'),
                'messages': [
                    {'role': 'system', 'content': (
                        'You are SmartBuddy, a friendly assistant for a college. Answer using only the '
                        'provided, role-scoped SmartClass context. Do not infer or invent personal, '
                        'academic, attendance, exam, or campus records. If context lacks the answer, '
                        'say so and suggest the relevant dashboard. Keep answers concise. Context: ' + safe_context
                    )},
                    {'role': 'user', 'content': prompt},
                ],
            }).encode()
            req = urllib.request.Request(endpoint, data=payload, headers={
                'Authorization': 'Bearer ' + api_key,
                'Content-Type': 'application/json',
            })
            with urllib.request.urlopen(req, timeout=8) as response:
                result = json.loads(response.read().decode())
                generated = result['choices'][0]['message']['content'].strip()
                if generated:
                    answer = generated[:4000]
        except Exception:
            app.logger.info('SmartBuddy LLM unavailable; using its rule-based response.')

    db.execute("INSERT INTO chatbot_messages(conversation_id,role,message) VALUES(?,'assistant',?)",
               (conversation['id'], answer))
    db.commit()
    return jsonify({'answer': answer})


def _smartbuddy_answer(db, role, prompt):
    """Answer record questions with queries scoped to the authenticated actor."""
    words = prompt.lower()
    today = date.today()
    today_text = today.isoformat()
    weekday = today.weekday()
    safe_context = ''

    if role == 'student':
        student = _current_student(db)
        if not student:
            return 'I could not find a student profile linked to this account. Please contact your administrator.', ''
        student_number = student['student_number']
        semester_id = student['semester_id']
        if any(term in words for term in ('attendance', 'absent', 'present', 'percentage')):
            rows = db.execute("""SELECT sub.name,COUNT(ar.id) total,
                SUM(CASE WHEN ar.status IN ('present','late') THEN 1 ELSE 0 END) attended
                FROM subjects sub LEFT JOIN timetable_entries te ON te.subject_id=sub.id
                AND te.timetable_version=(SELECT MAX(timetable_version) FROM timetable_entries)
                LEFT JOIN attendance_records ar ON ar.entry_id=te.id AND ar.student_number=?
                WHERE sub.semester_id=? GROUP BY sub.id ORDER BY sub.name""",
                (student_number, semester_id)).fetchall()
            items = [f"{r['name']}: {round(100 * (r['attended'] or 0) / r['total'], 1)}% ({r['attended'] or 0}/{r['total']})"
                     for r in rows if r['total']]
            overall = db.execute("""SELECT COUNT(*) total,SUM(CASE WHEN ar.status IN ('present','late') THEN 1 ELSE 0 END) attended
                FROM timetable_entries te JOIN attendance_records ar ON ar.entry_id=te.id
                WHERE te.semester_id=? AND ar.student_number=? AND te.timetable_version=(SELECT MAX(timetable_version) FROM timetable_entries)""",
                (semester_id, student_number)).fetchone()
            total_pct = round(100 * (overall['attended'] or 0) / overall['total'], 1) if overall['total'] else None
            answer = 'Your overall recorded attendance is ' + (f"{total_pct}% ({overall['attended'] or 0}/{overall['total']} classes). " if total_pct is not None else 'not available yet. ')
            answer += 'By subject: ' + ('; '.join(items) + '.' if items else 'attendance has not been recorded yet.')
            return answer, answer
        if any(term in words for term in ('exam', 'examination', 'test')):
            rows = db.execute("""SELECT e.exam_date,e.start_time,e.end_time,sub.name subject,cr.name room FROM examinations e
                JOIN subjects sub ON sub.id=e.subject_id JOIN classrooms cr ON cr.id=e.classroom_id
                WHERE e.semester_id=? AND e.status='published' AND e.exam_date>=? ORDER BY e.exam_date,e.start_time""",
                (semester_id, today_text)).fetchall()
            answer = 'Your upcoming published exams: ' + ('; '.join(f"{r['subject']} on {r['exam_date']} at {r['start_time']}–{r['end_time']} in {r['room']}" for r in rows) if rows else 'there are no upcoming published exams.')
            return answer, answer
        if any(term in words for term in ('timetable', 'schedule', 'class', 'today', 'tomorrow')):
            day = (weekday + (1 if 'tomorrow' in words else 0)) % 7
            rows = db.execute("""SELECT sub.name subject,te.day_of_week,ts.start_time,ts.end_time,cr.name room
                FROM timetable_entries te JOIN subjects sub ON sub.id=te.subject_id JOIN timeslots ts ON ts.id=te.timeslot_id
                JOIN classrooms cr ON cr.id=te.classroom_id WHERE te.semester_id=? AND te.day_of_week=?
                AND te.timetable_version=(SELECT MAX(timetable_version) FROM timetable_entries) ORDER BY ts.slot_number""",
                (semester_id, day)).fetchall() if day < 5 else []
            day_name = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][day]
            answer = f"Your {day_name} timetable: " + ('; '.join(f"{r['start_time']}–{r['end_time']} {r['subject']} in {r['room']}" for r in rows) if rows else 'no classes are scheduled.')
            return answer, answer
        if any(term in words for term in ('assignment', 'deadline', 'due', 'homework')):
            rows = db.execute("""SELECT a.title,a.due_date,sub.name subject FROM assignments a JOIN subjects sub ON sub.id=a.subject_id
                WHERE sub.semester_id=? AND a.due_date>=? ORDER BY a.due_date""", (semester_id, today_text)).fetchall()
            answer = 'Your upcoming assignments: ' + ('; '.join(f"{r['title']} ({r['subject']}) due {r['due_date']}" for r in rows) if rows else 'there are no upcoming assignments.')
            return answer, answer
        if any(term in words for term in ('mark', 'grade', 'score', 'result')):
            rows = db.execute("""SELECT sub.name subject,m.assessment_name,m.marks,m.max_marks FROM internal_marks m
                JOIN subjects sub ON sub.id=m.subject_id WHERE m.student_id=? ORDER BY m.created_at DESC""", (student['id'],)).fetchall()
            answer = 'Your recorded marks: ' + ('; '.join(f"{r['subject']} · {r['assessment_name']}: {r['marks']}/{r['max_marks']}" for r in rows) if rows else 'no marks have been recorded yet.')
            return answer, answer
        if any(term in words for term in ('college', 'campus', 'announcement', 'notification', 'notice', 'news')):
            rows = db.execute("""SELECT message,created_at FROM notifications WHERE user_type='student'
                AND (user_id IS NULL OR user_id=?) ORDER BY created_at DESC LIMIT 8""", (session['user_id'],)).fetchall()
            answer = 'Your latest campus updates: ' + ('; '.join(f"{r['created_at']}: {r['message'].replace('Admin message:', '').replace('Announcement:', '').strip()}" for r in rows) if rows else 'there are no recent announcements. Check your Notifications page for new updates.')
            return answer, answer
        safe_context = f"Student {student['name']} is enrolled in {student['course_name']}, semester {student['semester_number']}. Do not disclose records for other students."
        return 'I can help with your attendance, timetable, upcoming exams, assignments, marks, and campus announcements. What would you like to check?', safe_context

    if role == 'faculty':
        faculty_id = session.get('linked_id')
        faculty = db.execute("SELECT name FROM faculty WHERE id=?", (faculty_id,)).fetchone()
        if not faculty:
            return 'I could not find a faculty profile linked to this account. Please contact your administrator.', ''
        scope = "sub.id IN (SELECT subject_id FROM faculty_subjects WHERE faculty_id=?)"
        if any(term in words for term in ('attendance', 'absent', 'present', 'percentage')):
            rows = db.execute(f"""SELECT sub.name subject,COUNT(ar.id) total,
                SUM(CASE WHEN ar.status IN ('present','late') THEN 1 ELSE 0 END) attended,
                COUNT(DISTINCT ar.student_number) students
                FROM subjects sub JOIN timetable_entries te ON te.subject_id=sub.id
                LEFT JOIN attendance_records ar ON ar.entry_id=te.id AND ar.attendance_date=?
                WHERE {scope} AND te.timetable_version=(SELECT MAX(timetable_version) FROM timetable_entries)
                GROUP BY sub.id ORDER BY sub.name""", (today_text, faculty_id)).fetchall()
            items = [f"{r['subject']}: {r['attended'] or 0}/{r['total']} marked records across {r['students']} students" for r in rows]
            answer = "Today's attendance for your subjects: " + ('; '.join(items) if items else 'no attendance records have been entered yet.')
            return answer, answer
        if any(term in words for term in ('student', 'class summary', 'class size', 'how many')):
            rows = db.execute(f"""SELECT sub.name subject,COUNT(DISTINCT st.id) students FROM subjects sub
                LEFT JOIN students st ON st.semester_id=sub.semester_id WHERE {scope} GROUP BY sub.id ORDER BY sub.name""",
                (faculty_id,)).fetchall()
            answer = 'Your class summaries: ' + ('; '.join(f"{r['subject']}: {r['students']} students" for r in rows) if rows else 'no assigned classes were found.')
            return answer, answer
        if any(term in words for term in ('assignment', 'academic task', 'deadline', 'due')):
            rows = db.execute("""SELECT a.title,a.due_date,sub.name subject FROM assignments a
                JOIN subjects sub ON sub.id=a.subject_id WHERE a.created_by=? AND a.due_date>=? ORDER BY a.due_date""",
                (faculty_id, today_text)).fetchall()
            answer = 'Your upcoming assignments: ' + ('; '.join(f"{r['title']} ({r['subject']}) due {r['due_date']}" for r in rows) if rows else 'you have no upcoming assignments posted.')
            return answer, answer
        if any(term in words for term in ('today', 'timetable', 'schedule', 'class', 'tomorrow')):
            day = (weekday + (1 if 'tomorrow' in words else 0)) % 7
            rows = db.execute("""SELECT sub.name subject,te.day_of_week,ts.start_time,ts.end_time,cr.name room FROM timetable_entries te
                JOIN subjects sub ON sub.id=te.subject_id JOIN timeslots ts ON ts.id=te.timeslot_id JOIN classrooms cr ON cr.id=te.classroom_id
                WHERE te.faculty_id=? AND te.day_of_week=? AND te.timetable_version=(SELECT MAX(timetable_version) FROM timetable_entries)
                ORDER BY ts.slot_number""", (faculty_id, day)).fetchall() if day < 5 else []
            day_name = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][day]
            answer = f"Your {day_name} teaching schedule: " + ('; '.join(f"{r['start_time']}–{r['end_time']} {r['subject']} in {r['room']}" for r in rows) if rows else 'no classes are scheduled.')
            return answer, answer
        rows = db.execute("SELECT sub.name FROM subjects sub WHERE " + scope + " ORDER BY sub.name", (faculty_id,)).fetchall()
        safe_context = 'Faculty member ' + faculty['name'] + ' is assigned to: ' + (', '.join(r['name'] for r in rows) if rows else 'no subjects currently.')
        return 'I can look up today’s teaching schedule, attendance summaries for your classes, and class sizes. Which would help?', safe_context

    if role == 'admin':
        if any(term in words for term in ('student', 'faculty', 'statistics', 'stats', 'enrollment')):
            students = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            faculty = db.execute("SELECT COUNT(*) FROM faculty").fetchone()[0]
            semesters = db.execute("SELECT COUNT(*) FROM semesters").fetchone()[0]
            answer = f"Current academic overview: {students} students, {faculty} faculty members, and {semesters} semesters."
            return answer, answer
        if any(term in words for term in ('attendance', 'absent', 'present', 'percentage')):
            row = db.execute("""SELECT COUNT(*) total,SUM(CASE WHEN status IN ('present','late') THEN 1 ELSE 0 END) attended,
                COUNT(DISTINCT student_number) students FROM attendance_records WHERE attendance_date=?""", (today_text,)).fetchone()
            pct = round(100 * row['attended'] / row['total'], 1) if row['total'] else None
            answer = f"Today's attendance: {row['attended'] or 0}/{row['total']} recorded marks across {row['students']} students" + (f" ({pct}%)." if pct is not None else '; attendance has not been recorded yet.')
            return answer, answer
        if any(term in words for term in ('room', 'classroom', 'capacity', 'space')):
            rows = db.execute("SELECT name,capacity,room_type FROM classrooms WHERE is_active=1 ORDER BY name").fetchall()
            answer = f"There are {len(rows)} active classrooms" + (': ' + '; '.join(f"{r['name']} ({r['capacity']} seats, {r['room_type']})" for r in rows) if rows else '.')
            return answer, answer
        if any(term in words for term in ('exam', 'examination', 'schedule')):
            rows = db.execute("SELECT status,COUNT(*) count FROM examinations WHERE exam_date>=? GROUP BY status", (today_text,)).fetchall()
            counts = {r['status']: r['count'] for r in rows}
            answer = f"Upcoming examinations: {counts.get('published', 0)} published and {counts.get('draft', 0)} drafts. You can review or generate schedules in Examination Scheduler."
            return answer, answer
        answer = 'I can summarize student and faculty counts, today’s attendance, active classrooms, and upcoming examination schedules. What would you like to see?'
        return answer, 'SmartClass has admin dashboard tools for enrollment, attendance, classrooms, and examination scheduling.'

    return 'I could not identify your SmartClass role. Please sign in again.', ''


# ─── Auth API ────────────────────────────────────────────────────────

@app.route('/api/login', methods=['POST'])
def api_login():
    data = get_json_data()
    username = data.get('username', '').strip()
    password = data.get('password', '')

    if not username:
        return jsonify({'status': 'error', 'message': 'Username is required'}), 400
    if not password:
        return jsonify({'status': 'error', 'message': 'Password is required'}), 400

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    if not user:
        return jsonify({'status': 'error', 'message': 'Username not found'}), 401

    if user['password_hash'] != password:
        return jsonify({'status': 'error', 'message': 'Wrong password'}), 401

    session['user_id'] = user['id']
    session['username'] = user['username']
    session['role'] = user['role']
    session['linked_id'] = user['linked_id']
    session['student_id'] = user['student_id'] if 'student_id' in user.keys() else None
    return jsonify({'status': 'success', 'role': user['role']})


@app.route('/api/logout', methods=['POST'])
def api_logout():
    session.clear()
    return jsonify({'status': 'success'})


# ─── Department API ──────────────────────────────────────────────────

@app.route('/api/departments', methods=['GET'])
@roles_required('admin')
def get_departments():
    db = get_db()
    rows = db.execute("SELECT * FROM departments ORDER BY name").fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/departments', methods=['POST'])
@roles_required('admin')
def add_department():
    data = get_json_data()
    db = get_db()
    try:
        db.execute("INSERT INTO departments (name, code, head_of_department) VALUES (?, ?, ?)",
                   (data['name'], data['code'], data.get('head_of_department', '')))
        db.commit()
        return jsonify({'status': 'created'}), 201
    except KeyError as e:
        return jsonify({'error': f"Missing field: {e.args[0]}"}), 400
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/departments/<int:dept_id>', methods=['PUT'])
@roles_required('admin')
def update_department(dept_id):
    data = get_json_data()
    db = get_db()
    try:
        db.execute("UPDATE departments SET name=?, code=?, head_of_department=? WHERE id=?",
                   (data['name'], data['code'], data.get('head_of_department', ''), dept_id))
        db.commit()
        return jsonify({'status': 'updated'})
    except KeyError as e:
        return jsonify({'error': f"Missing field: {e.args[0]}"}), 400
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/departments/<int:dept_id>', methods=['DELETE'])
@roles_required('admin')
def delete_department(dept_id):
    db = get_db()
    try:
        db.execute("DELETE FROM departments WHERE id=?", (dept_id,))
        db.commit()
        return jsonify({'status': 'deleted'})
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


# ─── Course API ──────────────────────────────────────────────────────

@app.route('/api/courses', methods=['GET'])
@roles_required('admin')
def get_courses():
    db = get_db()
    rows = db.execute("""
        SELECT c.*, d.name as department_name
        FROM courses c JOIN departments d ON c.department_id = d.id
        ORDER BY c.name
    """).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/courses', methods=['POST'])
@roles_required('admin')
def add_course():
    data = get_json_data()
    db = get_db()
    try:
        db.execute("INSERT INTO courses (name, code, department_id, semester_count) VALUES (?, ?, ?, ?)",
                   (data['name'], data['code'], data['department_id'], data.get('semester_count', 8)))
        db.commit()
        return jsonify({'status': 'created'}), 201
    except KeyError as e:
        return jsonify({'error': f"Missing field: {e.args[0]}"}), 400
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


# ─── Semester API ────────────────────────────────────────────────────

@app.route('/api/semesters', methods=['GET'])
@roles_required('admin', 'student')
def get_semesters():
    db = get_db()
    rows = db.execute("""
        SELECT s.*, c.name as course_name, c.code as course_code
        FROM semesters s JOIN courses c ON s.course_id = c.id
        ORDER BY c.name, s.semester_number
    """).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/semesters', methods=['POST'])
@roles_required('admin')
def add_semester():
    data = get_json_data()
    db = get_db()
    try:
        db.execute("INSERT INTO semesters (course_id, semester_number, academic_year, student_count) VALUES (?, ?, ?, ?)",
                   (data['course_id'], data['semester_number'], data['academic_year'], data.get('student_count', 0)))
        db.commit()
        return jsonify({'status': 'created'}), 201
    except KeyError as e:
        return jsonify({'error': f"Missing field: {e.args[0]}"}), 400
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


# ─── Subject API ─────────────────────────────────────────────────────

@app.route('/api/subjects', methods=['GET'])
@roles_required('admin')
def get_subjects():
    db = get_db()
    rows = db.execute("""
        SELECT sub.*, s.semester_number, c.name as course_name
        FROM subjects sub
        JOIN semesters s ON sub.semester_id = s.id
        JOIN courses c ON s.course_id = c.id
        ORDER BY c.name, s.semester_number, sub.name
    """).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/subjects', methods=['POST'])
@roles_required('admin')
def add_subject():
    data = get_json_data()
    db = get_db()
    try:
        db.execute(
            "INSERT INTO subjects (name, code, semester_id, lectures_per_week, is_lab, priority) VALUES (?, ?, ?, ?, ?, ?)",
            (data['name'], data['code'], data['semester_id'],
             data.get('lectures_per_week', 3), data.get('is_lab', 0), data.get('priority', 5)))
        db.commit()
        return jsonify({'status': 'created'}), 201
    except KeyError as e:
        return jsonify({'error': f"Missing field: {e.args[0]}"}), 400
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


# ─── Faculty API ─────────────────────────────────────────────────────

@app.route('/api/faculty', methods=['GET'])
@roles_required('admin', 'faculty')
def get_faculty():
    db = get_db()
    query = """
        SELECT f.*, d.name as department_name
        FROM faculty f JOIN departments d ON f.department_id = d.id
    """
    args = []
    if session.get('role') == 'faculty':
        query += " WHERE f.id = ?"
        args.append(session.get('linked_id'))
    query += " ORDER BY f.name"
    rows = db.execute(query, args).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/faculty', methods=['POST'])
@roles_required('admin')
def add_faculty():
    data = get_json_data()
    db = get_db()
    try:
        db.execute(
            "INSERT INTO faculty (name, email, department_id, designation, max_hours_per_day, max_hours_per_week) VALUES (?, ?, ?, ?, ?, ?)",
            (data['name'], data['email'], data['department_id'],
             data.get('designation', ''), data.get('max_hours_per_day', 6), data.get('max_hours_per_week', 25)))
        db.commit()
        return jsonify({'status': 'created'}), 201
    except KeyError as e:
        return jsonify({'error': f"Missing field: {e.args[0]}"}), 400
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/faculty-subjects', methods=['GET'])
@roles_required('admin', 'faculty')
def get_faculty_subjects():
    db = get_db()
    query = """
        SELECT fs.*, f.name as faculty_name, sub.name as subject_name, sub.code as subject_code
        FROM faculty_subjects fs
        JOIN faculty f ON fs.faculty_id = f.id
        JOIN subjects sub ON fs.subject_id = sub.id
    """
    args = []
    if session.get('role') == 'faculty':
        query += " WHERE fs.faculty_id = ?"
        args.append(session.get('linked_id'))
    rows = db.execute(query, args).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/faculty-subjects', methods=['POST'])
@roles_required('admin')
def add_faculty_subject():
    data = get_json_data()
    db = get_db()
    try:
        db.execute("INSERT INTO faculty_subjects (faculty_id, subject_id, preference_score) VALUES (?, ?, ?)",
                   (data['faculty_id'], data['subject_id'], data.get('preference_score', 5)))
        db.commit()
        return jsonify({'status': 'created'}), 201
    except KeyError as e:
        return jsonify({'error': f"Missing field: {e.args[0]}"}), 400
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


# ─── Classroom API ───────────────────────────────────────────────────

@app.route('/api/classrooms', methods=['GET'])
@roles_required('admin', 'student')
def get_classrooms():
    db = get_db()
    rows = db.execute("SELECT * FROM classrooms ORDER BY name").fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/classrooms', methods=['POST'])
@roles_required('admin')
def add_classroom():
    data = get_json_data()
    db = get_db()
    try:
        db.execute(
            "INSERT INTO classrooms (name, building, floor, capacity, room_type, has_projector, has_ac) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (data['name'], data.get('building', ''), data.get('floor', 0),
             data['capacity'], data.get('room_type', 'lecture'),
             data.get('has_projector', 1), data.get('has_ac', 0)))
        db.commit()
        return jsonify({'status': 'created'}), 201
    except KeyError as e:
        return jsonify({'error': f"Missing field: {e.args[0]}"}), 400
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


# ─── Timeslot API ────────────────────────────────────────────────────

@app.route('/api/timeslots', methods=['GET'])
@roles_required('admin', 'faculty', 'student')
def get_timeslots():
    db = get_db()
    rows = db.execute("SELECT * FROM timeslots ORDER BY slot_number").fetchall()
    return jsonify(dict_rows(rows))


# ─── Timetable Generation API ───────────────────────────────────────

@app.route('/api/generate', methods=['POST'])
@roles_required('admin')
def generate_timetable():
    """Main endpoint: triggers the full ML pipeline."""
    db = get_db()
    params = get_json_data()

    data = _load_scheduling_data(db)
    if not data['subjects']:
        return jsonify({'error': 'No subjects found. Add data first.'}), 400
    if not data['faculty_subjects']:
        return jsonify({'error': 'No faculty-subject mappings found.'}), 400

    pipeline = SchedulingPipeline(data)
    result = pipeline.run(
        use_ml=params.get('use_ml', True),
        ga_generations=params.get('ga_generations', 80),
        ga_population=params.get('ga_population', 25),
    )

    if result['status'] == 'success':
        version = _get_next_version(db)
        _save_timetable(db, result['schedule'], version)
        _log_generation(db, version, result)
        _notify_students_timetable_generated(db, version)
        result['timetable_version'] = version

    return jsonify(result)


@app.route('/api/timetable', methods=['GET'])
@roles_required('admin', 'faculty', 'student')
def get_timetable():
    """Get the latest generated timetable, with optional filters."""
    db = get_db()
    version = request.args.get('version')
    semester_id = request.args.get('semester_id')
    faculty_id = request.args.get('faculty_id')

    query = """
        SELECT te.*,
               sub.name as subject_name, sub.code as subject_code, sub.is_lab,
               f.name as faculty_name,
               cr.name as classroom_name, cr.room_type,
               ts.start_time, ts.end_time, ts.label as slot_label,
               s.semester_number, c.name as course_name
        FROM timetable_entries te
        JOIN subjects sub ON te.subject_id = sub.id
        JOIN faculty f ON te.faculty_id = f.id
        JOIN classrooms cr ON te.classroom_id = cr.id
        JOIN timeslots ts ON te.timeslot_id = ts.id
        JOIN semesters s ON te.semester_id = s.id
        JOIN courses c ON s.course_id = c.id
    """
    conditions = []
    args = []

    if version:
        conditions.append("te.timetable_version = ?")
        args.append(int(version))
    else:
        conditions.append("te.timetable_version = (SELECT MAX(timetable_version) FROM timetable_entries)")

    if session.get('role') == 'student':
        conditions.append("te.semester_id = ?")
        args.append(int(session.get('linked_id')))
    elif semester_id:
        conditions.append("te.semester_id = ?")
        args.append(int(semester_id))

    if session.get('role') == 'faculty':
        conditions.append("te.faculty_id = ?")
        args.append(int(session.get('linked_id')))
    elif faculty_id:
        conditions.append("te.faculty_id = ?")
        args.append(int(faculty_id))

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY te.day_of_week, ts.slot_number"

    rows = db.execute(query, args).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/timetable/versions', methods=['GET'])
@roles_required('admin')
def get_versions():
    db = get_db()
    rows = db.execute("""
        SELECT DISTINCT timetable_version, COUNT(*) as entry_count,
               MIN(created_at) as created_at
        FROM timetable_entries GROUP BY timetable_version ORDER BY timetable_version DESC
    """).fetchall()
    return jsonify(dict_rows(rows))


# ─── Swap Requests API ──────────────────────────────────────────────

@app.route('/api/swap-requests', methods=['GET'])
@roles_required('admin', 'faculty')
def get_swap_requests():
    db = get_db()
    query = """
        SELECT sr.*, f.name as faculty_name,
               sub.name as subject_name, ts.label as current_slot
        FROM swap_requests sr
        JOIN faculty f ON sr.faculty_id = f.id
        JOIN timetable_entries te ON sr.entry_id = te.id
        JOIN subjects sub ON te.subject_id = sub.id
        JOIN timeslots ts ON te.timeslot_id = ts.id
    """
    args = []
    if session.get('role') == 'faculty':
        query += " WHERE sr.faculty_id = ?"
        args.append(session.get('linked_id'))
    query += " ORDER BY sr.created_at DESC"
    rows = db.execute(query, args).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/swap-requests', methods=['POST'])
@roles_required('faculty')
def create_swap_request():
    data = get_json_data()
    db = get_db()
    try:
        faculty_id = int(session.get('linked_id'))
        entry = db.execute(
            "SELECT id FROM timetable_entries WHERE id = ? AND faculty_id = ?",
            (data['entry_id'], faculty_id)
        ).fetchone()
        if not entry:
            return jsonify({'error': 'You can only request swaps for your own timetable entries'}), 403
        db.execute(
            "INSERT INTO swap_requests (faculty_id, entry_id, requested_day, requested_timeslot_id, reason) VALUES (?, ?, ?, ?, ?)",
            (faculty_id, data['entry_id'], data.get('requested_day'),
             data.get('requested_timeslot_id'), data.get('reason', '')))
        db.commit()
        return jsonify({'status': 'created'}), 201
    except KeyError as e:
        return jsonify({'error': f"Missing field: {e.args[0]}"}), 400
    except sqlite3.IntegrityError as e:
        return jsonify({'error': str(e)}), 400


# ─── Attendance API ────────────────────────────────────────────────

@app.route('/api/faculty-attendance/classes', methods=['GET'])
@roles_required('faculty')
def get_attendance_classes():
    """Return the faculty's latest scheduled classes for attendance marking."""
    db = get_db()
    rows = db.execute("""
        SELECT te.id, te.semester_id, sub.name AS subject_name, sub.code AS subject_code,
               s.semester_number, c.code AS course_code, te.day_of_week,
               ts.start_time, ts.end_time, ts.label AS slot_label
        FROM timetable_entries te
        JOIN subjects sub ON te.subject_id = sub.id
        JOIN semesters s ON te.semester_id = s.id
        JOIN courses c ON s.course_id = c.id
        JOIN timeslots ts ON te.timeslot_id = ts.id
        WHERE te.faculty_id = ?
          AND te.timetable_version = (SELECT MAX(timetable_version) FROM timetable_entries)
        ORDER BY te.day_of_week, ts.slot_number
    """, (int(session['linked_id']),)).fetchall()
    return jsonify(dict_rows(rows))


def _attendance_entry(db, entry_id):
    return db.execute("""
        SELECT te.id, te.semester_id, s.student_count, c.code AS course_code,
               s.semester_number, sub.code AS subject_code, sub.name AS subject_name
        FROM timetable_entries te
        JOIN semesters s ON te.semester_id = s.id
        JOIN courses c ON s.course_id = c.id
        JOIN subjects sub ON te.subject_id = sub.id
        WHERE te.id = ? AND te.faculty_id = ?
    """, (entry_id, int(session['linked_id']))).fetchone()


@app.route('/api/faculty-attendance', methods=['GET'])
@roles_required('faculty')
def get_faculty_attendance():
    entry_id = request.args.get('entry_id', type=int)
    attendance_date = request.args.get('date', '')
    if not entry_id or not attendance_date:
        return jsonify({'error': 'Class and date are required'}), 400

    db = get_db()
    entry = _attendance_entry(db, entry_id)
    if not entry:
        return jsonify({'error': 'You can only record attendance for your own classes'}), 403

    records = db.execute("""
        SELECT student_number, status FROM attendance_records
        WHERE entry_id = ? AND attendance_date = ?
    """, (entry_id, attendance_date)).fetchall()
    status_by_student = {row['student_number']: row['status'] for row in records}
    prefix = f"{entry['course_code']}{entry['semester_number']}"
    student_names = {
        row['student_number']: row['name']
        for row in db.execute(
            "SELECT student_number, name FROM students WHERE semester_id = ?",
            (entry['semester_id'],),
        ).fetchall()
    }
    students = [
        {'student_number': f'{prefix}-{number:03d}',
         'name': student_names.get(
             f'{prefix}-{number:03d}',
             f'Student {number:03d}',
         ),
         'status': status_by_student.get(f'{prefix}-{number:03d}', 'present')}
        for number in range(1, (entry['student_count'] or 0) + 1)
    ]
    return jsonify({'entry': dict(entry), 'date': attendance_date, 'students': students})


@app.route('/api/faculty-attendance', methods=['POST'])
@roles_required('faculty')
def save_faculty_attendance():
    data = get_json_data()
    entry_id = data.get('entry_id')
    attendance_date = data.get('date', '')
    students = data.get('students', [])
    if not entry_id or not attendance_date or not isinstance(students, list):
        return jsonify({'error': 'Class, date, and student statuses are required'}), 400

    db = get_db()
    entry = _attendance_entry(db, int(entry_id))
    if not entry:
        return jsonify({'error': 'You can only record attendance for your own classes'}), 403

    allowed_statuses = {'present', 'absent', 'late', 'excused'}
    try:
        for student in students:
            if student.get('status') not in allowed_statuses or not student.get('student_number'):
                return jsonify({'error': 'Each student must have a valid attendance status'}), 400
            db.execute("""
                INSERT INTO attendance_records (entry_id, attendance_date, student_number, status)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(entry_id, attendance_date, student_number) DO UPDATE SET
                    status = excluded.status, updated_at = CURRENT_TIMESTAMP
            """, (int(entry_id), attendance_date, student['student_number'], student['status']))
        db.commit()
        return jsonify({'status': 'saved', 'count': len(students)})
    except sqlite3.IntegrityError as e:
        db.rollback()
        return jsonify({'error': str(e)}), 400


@app.route('/api/swap-requests/<int:req_id>/approve', methods=['POST'])
@roles_required('admin')
def approve_swap(req_id):
    db = get_db()
    req = dict_row(db.execute("SELECT * FROM swap_requests WHERE id=?", (req_id,)).fetchone())
    if not req:
        return jsonify({'error': 'Not found'}), 404

    if req['requested_day'] is not None:
        db.execute("UPDATE timetable_entries SET day_of_week=? WHERE id=?",
                   (req['requested_day'], req['entry_id']))
    if req['requested_timeslot_id']:
        db.execute("UPDATE timetable_entries SET timeslot_id=? WHERE id=?",
                   (req['requested_timeslot_id'], req['entry_id']))

    db.execute("UPDATE swap_requests SET status='approved' WHERE id=?", (req_id,))
    db.commit()
    return jsonify({'status': 'approved'})


@app.route('/api/swap-requests/<int:req_id>/reject', methods=['POST'])
@roles_required('admin')
def reject_swap(req_id):
    db = get_db()
    db.execute("UPDATE swap_requests SET status='rejected' WHERE id=?", (req_id,))
    db.commit()
    return jsonify({'status': 'rejected'})


@app.route('/api/swap-requests/<int:req_id>', methods=['DELETE'])
@roles_required('admin')
def delete_swap_request(req_id):
    db = get_db()
    cursor = db.execute("DELETE FROM swap_requests WHERE id=?", (req_id,))
    db.commit()
    if cursor.rowcount == 0:
        return jsonify({'error': 'Swap request not found'}), 404
    return jsonify({'status': 'deleted'})


@app.route('/api/swap-requests/clear', methods=['DELETE'])
@roles_required('admin')
def clear_swap_requests():
    db = get_db()
    db.execute("DELETE FROM swap_requests")
    db.commit()
    return jsonify({'status': 'deleted'})


# ─── Analytics API ───────────────────────────────────────────────────

@app.route('/api/analytics/overview', methods=['GET'])
@roles_required('admin')
def analytics_overview():
    db = get_db()
    stats = {
        'departments': db.execute("SELECT COUNT(*) FROM departments").fetchone()[0],
        'courses': db.execute("SELECT COUNT(*) FROM courses").fetchone()[0],
        'subjects': db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
        'faculty': db.execute("SELECT COUNT(*) FROM faculty").fetchone()[0],
        'classrooms': db.execute("SELECT COUNT(*) FROM classrooms").fetchone()[0],
        'timetable_entries': db.execute("SELECT COUNT(*) FROM timetable_entries").fetchone()[0],
    }

    logs = db.execute("""
        SELECT * FROM generation_logs ORDER BY created_at DESC LIMIT 5
    """).fetchall()
    stats['recent_generations'] = dict_rows(logs)

    return jsonify(stats)


@app.route('/api/analytics/faculty-workload', methods=['GET'])
@roles_required('admin')
def faculty_workload():
    db = get_db()
    rows = db.execute("""
        SELECT f.id, f.name, f.max_hours_per_week,
               COUNT(te.id) as assigned_hours,
               COUNT(DISTINCT te.day_of_week) as active_days
        FROM faculty f
        LEFT JOIN timetable_entries te ON f.id = te.faculty_id
            AND te.timetable_version = (SELECT MAX(timetable_version) FROM timetable_entries)
        GROUP BY f.id
        ORDER BY f.name
    """).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/analytics/room-utilization', methods=['GET'])
@roles_required('admin')
def room_utilization():
    db = get_db()
    rows = db.execute("""
        SELECT cr.id, cr.name, cr.capacity, cr.room_type,
               COUNT(te.id) as used_slots,
               30 as total_slots
        FROM classrooms cr
        LEFT JOIN timetable_entries te ON cr.id = te.classroom_id
            AND te.timetable_version = (SELECT MAX(timetable_version) FROM timetable_entries)
        GROUP BY cr.id
        ORDER BY cr.name
    """).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d['utilization_pct'] = round(d['used_slots'] / 30 * 100, 1)
        result.append(d)
    return jsonify(result)


# ─── Notifications API ──────────────────────────────────────────────

@app.route('/api/notifications', methods=['GET'])
@roles_required('student','faculty','admin')
def get_notifications():
    db = get_db()
    if session.get('role')=='admin':
        return jsonify(dict_rows(db.execute("SELECT * FROM notifications ORDER BY created_at DESC LIMIT 100").fetchall()))
    user_type=session.get('role')
    rows = db.execute("""
        SELECT *
        FROM notifications
        WHERE user_type = ? AND (user_id IS NULL OR user_id = ?)
        ORDER BY created_at DESC
        LIMIT 20
    """, (user_type,session.get('user_id'))).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/announcements', methods=['GET','POST'])
@roles_required('admin')
def announcements_api():
    db=get_db()
    if request.method=='GET':
        return jsonify(dict_rows(db.execute("SELECT MIN(id) id, user_type, message, MIN(created_at) created_at FROM notifications WHERE message LIKE 'Admin message:%' OR message LIKE 'Announcement:%' GROUP BY user_type,message,created_at ORDER BY created_at DESC LIMIT 100").fetchall()))
    data=get_json_data(); audience=data.get('audience','student'); message=(data.get('message') or '').strip()
    if audience not in ('student','faculty','all') or not message or len(message)>2000:return jsonify({'error':'Choose a valid audience and enter a message of up to 2000 characters'}),400
    kinds=('student','faculty') if audience=='all' else (audience,)
    for kind in kinds:
        recipients=db.execute("SELECT id FROM users WHERE role=?",(kind,)).fetchall()
        for recipient in recipients:
            db.execute("INSERT INTO notifications(user_type,user_id,message) VALUES(?,?,?)",(kind,recipient['id'],'Admin message: '+message))
    db.commit();return jsonify({'status':'published'}),201


@app.route('/api/notifications/mark-read', methods=['POST'])
@roles_required('student')
def mark_notifications_read():
    db = get_db()
    db.execute("""
        UPDATE notifications
        SET is_read = 1
        WHERE user_type = 'student' AND user_id = ?
    """, (session.get('user_id'),))
    db.commit()
    return jsonify({'status': 'success'})


@app.route('/api/notifications/<int:notification_id>', methods=['DELETE'])
@roles_required('student')
def delete_notification(notification_id):
    db = get_db()
    cursor = db.execute("""
        DELETE FROM notifications
        WHERE id = ?
          AND user_type = 'student'
          AND (user_id IS NULL OR user_id = ?)
    """, (notification_id, session.get('user_id')))
    db.commit()
    if cursor.rowcount == 0:
        return jsonify({'error': 'Notification not found'}), 404
    return jsonify({'status': 'success'})


@app.route('/api/notifications/clear', methods=['DELETE'])
@roles_required('student')
def clear_notifications():
    db = get_db()
    db.execute("""
        DELETE FROM notifications
        WHERE user_type = 'student'
          AND (user_id IS NULL OR user_id = ?)
    """, (session.get('user_id'),))
    db.commit()
    return jsonify({'status': 'success'})


# ─── Internal Helpers ────────────────────────────────────────────────

def _load_scheduling_data(db):
    return {
        'semesters': dict_rows(db.execute("SELECT * FROM semesters").fetchall()),
        'subjects': dict_rows(db.execute("SELECT * FROM subjects").fetchall()),
        'faculty': dict_rows(db.execute("SELECT * FROM faculty").fetchall()),
        'faculty_subjects': dict_rows(db.execute("SELECT * FROM faculty_subjects").fetchall()),
        'classrooms': dict_rows(db.execute("SELECT * FROM classrooms WHERE is_active=1").fetchall()),
        'timeslots': dict_rows(db.execute("SELECT * FROM timeslots ORDER BY slot_number").fetchall()),
        'faculty_availability': dict_rows(db.execute("SELECT * FROM faculty_availability").fetchall()),
        'history': dict_rows(db.execute("SELECT * FROM timetable_history").fetchall()),
        'days': [0, 1, 2, 3, 4],
    }


def _get_next_version(db):
    row = db.execute("SELECT MAX(timetable_version) FROM timetable_entries").fetchone()
    return (row[0] or 0) + 1


def _save_timetable(db, schedule, version):
    for entry in schedule:
        db.execute("""
            INSERT INTO timetable_entries
            (timetable_version, semester_id, subject_id, faculty_id, classroom_id, day_of_week, timeslot_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (version, entry['semester_id'], entry['subject_id'], entry['faculty_id'],
              entry['classroom_id'], entry['day_of_week'], entry['timeslot_id']))
    db.commit()


def _log_generation(db, version, result):
    analytics = result.get('analytics', {})
    steps = result.get('steps', [])
    algo_names = ', '.join(s['name'] for s in steps)
    db.execute("""
        INSERT INTO generation_logs
        (timetable_version, algorithm_used, fitness_score, conflicts_resolved, generation_time_seconds)
        VALUES (?, ?, ?, ?, ?)
    """, (version, algo_names, analytics.get('fitness_score', 0),
          analytics.get('conflicts', 0), analytics.get('generation_time_seconds', 0)))
    db.commit()


def _notify_students_timetable_generated(db, version):
    student_users = db.execute(
        "SELECT id, linked_id FROM users WHERE role = 'student'"
    ).fetchall()
    for user in student_users:
        semester_suffix = f" for semester {user['linked_id']}" if user['linked_id'] else ""
        message = f"New timetable version {version} is available{semester_suffix}. Please check your dashboard."
        db.execute(
            """
            INSERT INTO notifications (user_type, user_id, message, is_read)
            VALUES (?, ?, ?, 0)
            """,
            ('student', user['id'], message),
        )
    db.commit()


# ─── Student academic services ───────────────────────────────────────────────

def _current_student(db):
    student_id = session.get('student_id')
    if not student_id:
        return None
    return db.execute("""
        SELECT st.*, s.semester_number, s.academic_year, s.student_count,
               c.name AS course_name, c.code AS course_code
        FROM students st JOIN semesters s ON st.semester_id=s.id
        JOIN courses c ON s.course_id=c.id WHERE st.id=?
    """, (student_id,)).fetchone()


@app.route('/api/students', methods=['GET','POST'])
@roles_required('admin')
def students_api():
    db=get_db()
    if request.method=='GET':
        rows=db.execute("""SELECT st.id,st.student_number,st.name,st.semester_id,s.semester_number,s.academic_year,
            c.name course_name,c.code course_code FROM students st JOIN semesters s ON s.id=st.semester_id
            JOIN courses c ON c.id=s.course_id ORDER BY c.name,s.semester_number,st.name""").fetchall()
        return jsonify(dict_rows(rows))
    data=get_json_data();number=(data.get('student_number') or '').strip();name=(data.get('name') or '').strip()
    try:semester_id=int(data.get('semester_id'))
    except (ValueError,TypeError):return jsonify({'error':'A valid semester is required'}),400
    if not number or len(number)>80 or not name or len(name)>160:return jsonify({'error':'Student number and name are required'}),400
    if not db.execute("SELECT id FROM semesters WHERE id=?",(semester_id,)).fetchone():return jsonify({'error':'Semester not found'}),404
    try:
        existing=db.execute("SELECT id,semester_id FROM students WHERE student_number=?",(number,)).fetchone()
        if existing:
            if existing['semester_id']!=semester_id:return jsonify({'error':'That student number already belongs to another semester'}),409
            db.execute("UPDATE students SET name=? WHERE id=?",(name,existing['id']));db.commit()
            return jsonify({'id':existing['id'],'status':'updated'})
        cur=db.execute("INSERT INTO students(semester_id,student_number,name) VALUES(?,?,?)",(semester_id,number,name))
        count=db.execute("SELECT COUNT(*) FROM students WHERE semester_id=?",(semester_id,)).fetchone()[0]
        db.execute("UPDATE semesters SET student_count=MAX(COALESCE(student_count,0),?) WHERE id=?",(count,semester_id));db.commit()
        return jsonify({'id':cur.lastrowid,'status':'created'}),201
    except sqlite3.IntegrityError as exc:return jsonify({'error':str(exc)}),409


@app.route('/api/student/overview')
@roles_required('student')
def student_overview():
    db = get_db(); student = _current_student(db)
    if not student: return jsonify({'error': 'This student account is not linked to a roster record'}), 409
    attend = db.execute("""
        SELECT sub.name, sub.code, COUNT(ar.id) AS total,
               SUM(CASE WHEN ar.status IN ('present','late') THEN 1 ELSE 0 END) AS attended
        FROM subjects sub LEFT JOIN timetable_entries te ON te.subject_id=sub.id
            AND te.timetable_version=(SELECT MAX(timetable_version) FROM timetable_entries)
        LEFT JOIN attendance_records ar ON ar.entry_id=te.id AND ar.student_number=?
        WHERE sub.semester_id=? GROUP BY sub.id ORDER BY sub.name
    """, (student['student_number'], student['semester_id'])).fetchall()
    attendance = [{'subject': r['name'], 'code': r['code'], 'total': r['total'], 'attended': r['attended'] or 0,
                   'percentage': round(100*(r['attended'] or 0)/r['total'],1) if r['total'] else None} for r in attend]
    marked = [x for x in attendance if x['total']]
    overall = round(sum(x['attended'] for x in marked)*100/sum(x['total'] for x in marked),1) if marked else None
    for item in attendance:
        if item['percentage'] is not None and item['percentage'] < 75:
            message=f"Attendance alert: {item['code']} is at {item['percentage']}%. Please contact your faculty."
            exists=db.execute("SELECT 1 FROM notifications WHERE user_type='student' AND user_id=? AND message=?",(session['user_id'],message)).fetchone()
            if not exists:db.execute("INSERT INTO notifications(user_type,user_id,message) VALUES('student',?,?)",(session['user_id'],message))
    db.commit()
    exams = db.execute("""SELECT e.*, sub.name subject_name, sub.code subject_code, cr.name classroom_name
        FROM examinations e JOIN subjects sub ON e.subject_id=sub.id JOIN classrooms cr ON e.classroom_id=cr.id
        WHERE e.semester_id=? AND e.status='published' AND e.exam_date>=date('now') ORDER BY e.exam_date,e.start_time LIMIT 5""",
        (student['semester_id'],)).fetchall()
    marks = db.execute("""SELECT m.*,sub.name subject_name,sub.code subject_code FROM internal_marks m
        JOIN subjects sub ON m.subject_id=sub.id WHERE m.student_id=? ORDER BY m.created_at DESC""", (student['id'],)).fetchall()
    assignments = db.execute("""SELECT a.*,sub.name subject_name,sub.code subject_code FROM assignments a
        JOIN subjects sub ON a.subject_id=sub.id WHERE sub.semester_id=? AND a.due_date>=date('now') ORDER BY a.due_date LIMIT 8""",
        (student['semester_id'],)).fetchall()
    return jsonify({'student': dict(student), 'attendance': attendance, 'attendance_percentage': overall,
                    'examinations': dict_rows(exams), 'marks': dict_rows(marks), 'assignments': dict_rows(assignments)})


@app.route('/api/student/examinations')
@roles_required('student')
def student_examinations():
    db=get_db(); student=_current_student(db)
    if not student: return jsonify({'error':'Student account is not linked'}),409
    rows=db.execute("""SELECT e.exam_date,e.start_time,e.end_time,e.session_name,sub.name subject_name,
        sub.code subject_code,cr.name classroom_name,s.semester_number FROM examinations e
        JOIN subjects sub ON e.subject_id=sub.id JOIN classrooms cr ON e.classroom_id=cr.id
        JOIN semesters s ON e.semester_id=s.id WHERE e.semester_id=? AND e.status='published'
        ORDER BY e.exam_date,e.start_time""",(student['semester_id'],)).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/student/examinations.csv')
@roles_required('student')
def download_student_examinations():
    import csv, io
    db=get_db(); student=_current_student(db)
    if not student:return jsonify({'error':'Student account is not linked'}),409
    rows=db.execute("""SELECT e.exam_date,sub.name,sub.code,e.start_time,e.end_time,cr.name room,s.semester_number
        FROM examinations e JOIN subjects sub ON sub.id=e.subject_id JOIN classrooms cr ON cr.id=e.classroom_id
        JOIN semesters s ON s.id=e.semester_id WHERE e.semester_id=? AND e.status='published' ORDER BY e.exam_date,e.start_time""",(student['semester_id'],)).fetchall()
    output=io.StringIO(); writer=csv.writer(output);writer.writerow(['Exam date','Subject','Subject code','Start time','End time','Hall','Semester'])
    for row in rows:writer.writerow(tuple(row))
    return Response(output.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename="examination-timetable.csv"'})


@app.route('/api/student/support', methods=['GET','POST'])
@roles_required('student')
def student_support():
    db=get_db(); student=_current_student(db)
    if not student: return jsonify({'error':'Student account is not linked'}),409
    if request.method=='POST':
        data=get_json_data(); subject=(data.get('subject') or '').strip(); message=(data.get('message') or '').strip()
        if not subject or not message or len(subject)>160 or len(message)>4000: return jsonify({'error':'Subject and message are required (maximum 160 and 4000 characters)'}),400
        cur=db.execute("INSERT INTO support_tickets(student_id,subject,message) VALUES(?,?,?)",(student['id'],subject,message))
        db.execute("INSERT INTO notifications(user_type,user_id,message) VALUES('admin',NULL,?)",(f"New student support request #{cur.lastrowid}",))
        db.commit(); return jsonify({'id':cur.lastrowid,'status':'Pending'}),201
    rows=db.execute("""SELECT t.*, (SELECT json_group_array(json_object('message',r.message,'created_at',r.created_at))
        FROM support_replies r WHERE r.ticket_id=t.id) replies FROM support_tickets t
        WHERE t.student_id=? ORDER BY t.created_at DESC""",(student['id'],)).fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/student/leaves', methods=['GET','POST'])
@roles_required('student')
def student_leaves():
    db=get_db();student=_current_student(db)
    if not student:return jsonify({'error':'Student account is not linked'}),409
    if request.method=='GET':
        return jsonify(dict_rows(db.execute("SELECT * FROM leave_requests WHERE student_id=? ORDER BY created_at DESC",(student['id'],)).fetchall()))
    data=get_json_data();reason=(data.get('reason') or '').strip()
    try:
        start=datetime.strptime(data.get('start_date',''),'%Y-%m-%d').date();end=datetime.strptime(data.get('end_date',''),'%Y-%m-%d').date()
        if end<start or (end-start).days>60 or not reason or len(reason)>2000:raise ValueError()
    except (ValueError,TypeError):return jsonify({'error':'Enter a valid date range (up to 60 days) and reason'}),400
    cur=db.execute("INSERT INTO leave_requests(student_id,start_date,end_date,reason) VALUES(?,?,?,?)",(student['id'],start.isoformat(),end.isoformat(),reason))
    db.execute("INSERT INTO notifications(user_type,user_id,message) VALUES('admin',NULL,?)",(f"New leave request #{cur.lastrowid}",));db.commit()
    return jsonify({'id':cur.lastrowid,'status':'Pending'}),201


@app.route('/api/leaves', methods=['GET','PUT'])
@roles_required('admin','faculty')
def leaves_review():
    db=get_db()
    if request.method=='GET':
        query="""SELECT l.*,st.name student_name,st.student_number,sem.id semester_id,sem.semester_number,c.code course_code
            FROM leave_requests l JOIN students st ON st.id=l.student_id JOIN semesters sem ON sem.id=st.semester_id
            JOIN courses c ON c.id=sem.course_id""";args=[]
        if session['role']=='faculty':query+=" WHERE sem.id IN (SELECT DISTINCT sub.semester_id FROM faculty_subjects fs JOIN subjects sub ON sub.id=fs.subject_id WHERE fs.faculty_id=?)";args.append(session.get('linked_id'))
        return jsonify(dict_rows(db.execute(query+" ORDER BY CASE l.status WHEN 'Pending' THEN 0 ELSE 1 END,l.created_at DESC",args).fetchall()))
    data=get_json_data();request_id=data.get('id');status=data.get('status')
    if status not in ('Approved','Rejected'):return jsonify({'error':'Leave request status must be Approved or Rejected'}),400
    item=db.execute("SELECT l.id,st.semester_id,l.student_id FROM leave_requests l JOIN students st ON st.id=l.student_id WHERE l.id=?",(request_id,)).fetchone()
    if not item:return jsonify({'error':'Leave request not found'}),404
    if session['role']=='faculty' and not db.execute("SELECT 1 FROM faculty_subjects fs JOIN subjects sub ON sub.id=fs.subject_id WHERE fs.faculty_id=? AND sub.semester_id=?",(session.get('linked_id'),item['semester_id'])).fetchone():return jsonify({'error':'You are not authorized to review this request'}),403
    db.execute("UPDATE leave_requests SET status=?,reviewed_by=? WHERE id=?",(status,session['user_id'],request_id))
    user=db.execute("SELECT id FROM users WHERE student_id=? AND role='student'",(item['student_id'],)).fetchone()
    if user:db.execute("INSERT INTO notifications(user_type,user_id,message) VALUES('student',?,?)",(user['id'],f"Your leave request #{request_id} was {status.lower()}."))
    db.commit();return jsonify({'status':status})


@app.route('/api/support', methods=['GET','POST'])
@roles_required('admin','faculty')
def support_center():
    db=get_db()
    if request.method=='GET':
        query="""SELECT t.*,st.name student_name,st.student_number,sem.semester_number,c.code course_code
            FROM support_tickets t JOIN students st ON st.id=t.student_id JOIN semesters sem ON sem.id=st.semester_id
            JOIN courses c ON c.id=sem.course_id"""
        args=[]
        if session['role']=='faculty':
            query+=" WHERE sem.id IN (SELECT DISTINCT sub.semester_id FROM faculty_subjects fs JOIN subjects sub ON sub.id=fs.subject_id WHERE fs.faculty_id=?)";args.append(session.get('linked_id'))
        rows=db.execute(query+" ORDER BY CASE t.status WHEN 'Pending' THEN 0 ELSE 1 END,t.created_at DESC",args).fetchall()
        return jsonify(dict_rows(rows))
    data=get_json_data(); ticket_id=data.get('ticket_id'); message=(data.get('message') or '').strip(); status=data.get('status')
    ticket=db.execute("""SELECT t.id,st.semester_id FROM support_tickets t JOIN students st ON st.id=t.student_id WHERE t.id=?""",(ticket_id,)).fetchone()
    if not ticket: return jsonify({'error':'Ticket not found'}),404
    if session['role']=='faculty':
        authorized=db.execute("SELECT 1 FROM faculty_subjects fs JOIN subjects sub ON sub.id=fs.subject_id WHERE fs.faculty_id=? AND sub.semester_id=?",(session.get('linked_id'),ticket['semester_id'])).fetchone()
        if not authorized:return jsonify({'error':'You are not authorized to handle this student request'}),403
    if message:
        if len(message)>4000:return jsonify({'error':'Reply is too long'}),400
        db.execute("INSERT INTO support_replies(ticket_id,user_id,message) VALUES(?,?,?)",(ticket_id,session['user_id'],message))
    if status:
        if status not in ('Pending','In Progress','Resolved','Rejected'): return jsonify({'error':'Invalid status'}),400
        db.execute("UPDATE support_tickets SET status=?,assigned_to=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(status,session['user_id'],ticket_id))
    if message or status:
        student_user=db.execute("SELECT u.id FROM users u JOIN support_tickets t ON t.student_id=u.student_id WHERE t.id=? AND u.role='student'",(ticket_id,)).fetchone()
        if student_user:
            notice=f"Your support request #{ticket_id} was updated." if status else f"A reply was added to support request #{ticket_id}."
            db.execute("INSERT INTO notifications(user_type,user_id,message) VALUES('student',?,?)",(student_user['id'],notice))
    db.commit(); return jsonify({'status':'updated'})


@app.route('/api/student/chat', methods=['GET','POST','DELETE'])
@roles_required('student')
def student_chat():
    db=get_db(); student=_current_student(db)
    if not student:return jsonify({'error':'Student account is not linked'}),409
    user_id=session['user_id']
    if request.method=='DELETE':
        db.execute("DELETE FROM chatbot_conversations WHERE user_id=?",(user_id,)); db.commit(); return jsonify({'status':'cleared'})
    conv=db.execute("SELECT id FROM chatbot_conversations WHERE user_id=? ORDER BY id DESC LIMIT 1",(user_id,)).fetchone()
    if not conv:
        cur=db.execute("INSERT INTO chatbot_conversations(user_id) VALUES(?)",(user_id,)); conv={'id':cur.lastrowid}; db.commit()
    if request.method=='GET':
        return jsonify(dict_rows(db.execute("SELECT role,message,created_at FROM chatbot_messages WHERE conversation_id=? ORDER BY id",(conv['id'],)).fetchall()))
    prompt=(get_json_data().get('message') or '').strip()
    if not prompt or len(prompt)>1000:return jsonify({'error':'Enter a message up to 1000 characters'}),400
    db.execute("INSERT INTO chatbot_messages(conversation_id,role,message) VALUES(?,'user',?)",(conv['id'],prompt))
    lower=prompt.lower()
    if any(word in lower for word in ('attendance','absent','miss class','shortage')):
        records=db.execute("""SELECT sub.name,COUNT(ar.id) total,SUM(CASE WHEN ar.status IN ('present','late') THEN 1 ELSE 0 END) attended
            FROM subjects sub LEFT JOIN timetable_entries te ON te.subject_id=sub.id
            AND te.timetable_version=(SELECT MAX(timetable_version) FROM timetable_entries) LEFT JOIN attendance_records ar
            ON ar.entry_id=te.id AND ar.student_number=? WHERE sub.semester_id=? GROUP BY sub.id""",(student['student_number'],student['semester_id'])).fetchall()
        pieces=[]
        for row in records:
            pct=round(100*(row['attended'] or 0)/row['total'],1) if row['total'] else None
            if pct is not None: pieces.append(f"{row['name']}: {pct}% ({row['attended'] or 0}/{row['total']})")
        if 'miss' in lower and records:
            allowances=[]
            for row in records:
                if row['total']:
                    can_miss=max(0,int((row['attended'] or 0)/0.75-row['total']))
                    allowances.append(f"{row['name']}: {can_miss} more class{'es' if can_miss!=1 else ''} at a 75% minimum")
            answer='Estimated remaining absences before attendance falls below 75%: '+('; '.join(allowances) if allowances else 'attendance records are not available yet.')
        else:
            answer='Your subject-wise attendance is '+('; '.join(pieces)+'.' if pieces else 'not recorded yet.')
    elif any(word in lower for word in ('exam','examination')):
        rows=db.execute("SELECT exam_date,start_time,sub.name,cr.name room FROM examinations e JOIN subjects sub ON sub.id=e.subject_id JOIN classrooms cr ON cr.id=e.classroom_id WHERE e.semester_id=? AND e.status='published' ORDER BY exam_date,start_time",(student['semester_id'],)).fetchall()
        answer='Published exams: '+('; '.join(f"{r['name']} on {r['exam_date']} at {r['start_time']} in {r['room']}" for r in rows) if rows else 'No examination schedule has been published yet.')
    elif any(word in lower for word in ('timetable','class','tomorrow','schedule')):
        rows=db.execute("""SELECT sub.name,te.day_of_week,ts.start_time,cr.name room FROM timetable_entries te JOIN subjects sub ON sub.id=te.subject_id
            JOIN timeslots ts ON ts.id=te.timeslot_id JOIN classrooms cr ON cr.id=te.classroom_id WHERE te.semester_id=?
            AND te.timetable_version=(SELECT MAX(timetable_version) FROM timetable_entries) ORDER BY te.day_of_week,ts.slot_number""",(student['semester_id'],)).fetchall()
        weekdays=['Monday','Tuesday','Wednesday','Thursday','Friday']
        answer='Your weekly classes: '+('; '.join(f"{weekdays[r['day_of_week']]} {r['start_time']} {r['name']} ({r['room']})" for r in rows) if rows else 'No timetable is available yet.')
    elif any(word in lower for word in ('mark','grade','score','result')):
        rows=db.execute("SELECT sub.name,m.assessment_name,m.marks,m.max_marks FROM internal_marks m JOIN subjects sub ON sub.id=m.subject_id WHERE m.student_id=? ORDER BY m.created_at DESC",(student['id'],)).fetchall()
        answer='Your recorded internal marks: '+('; '.join(f"{r['name']} {r['assessment_name']}: {r['marks']}/{r['max_marks']}" for r in rows) if rows else 'No internal marks have been recorded yet.')
    elif any(word in lower for word in ('assignment','deadline','due')):
        rows=db.execute("SELECT a.title,a.due_date,sub.name FROM assignments a JOIN subjects sub ON sub.id=a.subject_id WHERE sub.semester_id=? ORDER BY a.due_date",(student['semester_id'],)).fetchall()
        answer='Assignments: '+('; '.join(f"{r['title']} ({r['name']}) due {r['due_date']}" for r in rows) if rows else 'No assignments have been posted yet.')
    elif any(word in lower for word in ('announcement','notification','news','notice')):
        rows=db.execute("SELECT message,created_at FROM notifications WHERE user_type='student' AND (user_id IS NULL OR user_id=?) ORDER BY created_at DESC LIMIT 8",(user_id,)).fetchall()
        answer='Recent campus announcements: '+('; '.join(f"{r['created_at']}: {r['message']}" for r in rows) if rows else 'There are no recent announcements.')
    else:
        answer='I can help with your attendance, timetable, published exams, internal marks, assignments, and support requests. For other academic rules, contact your faculty or submit a support request.'
    # Optional OpenAI-compatible endpoint; provide only the scoped answer context and question.
    api_key=os.environ.get('LLM_API_KEY'); endpoint=os.environ.get('LLM_API_URL'); model=os.environ.get('LLM_MODEL','gpt-4o-mini')
    if api_key and endpoint:
        try:
            payload=json.dumps({'model':model,'messages':[{'role':'system','content':'Answer only using this authenticated student context. If absent, say it is unavailable. Context: '+answer},{'role':'user','content':prompt}]}).encode()
            req=urllib.request.Request(endpoint,data=payload,headers={'Authorization':'Bearer '+api_key,'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=8) as response:
                result=json.loads(response.read().decode()); answer=result['choices'][0]['message']['content'].strip()
        except Exception:
            pass
    db.execute("INSERT INTO chatbot_messages(conversation_id,role,message) VALUES(?,'assistant',?)",(conv['id'],answer)); db.commit()
    return jsonify({'answer':answer})


# ─── Examination scheduling ─────────────────────────────────────────────────

def _exam_conflict(db, sem_id, room_id, faculty_id, day, start, end, ignore_id=None):
    sql="""SELECT e.id FROM examinations e WHERE e.exam_date=? AND e.start_time < ? AND e.end_time > ?
        AND (e.semester_id=? OR e.classroom_id=? OR (? IS NOT NULL AND e.invigilator_id=?))"""
    args=[day,end,start,sem_id,room_id,faculty_id,faculty_id]
    if ignore_id: sql+=" AND e.id<>?"; args.append(ignore_id)
    return db.execute(sql, args).fetchone() is not None


@app.route('/api/examinations', methods=['GET','POST'])
@roles_required('admin','student','faculty')
def examinations_api():
    db=get_db()
    if request.method=='POST' and session.get('role')!='admin':return jsonify({'error':'Forbidden'}),403
    if request.method=='GET':
        query="""SELECT e.*,sub.name subject_name,sub.code subject_code,s.semester_number,s.academic_year,
            c.code course_code,cr.name classroom_name,f.name invigilator_name FROM examinations e
            JOIN subjects sub ON sub.id=e.subject_id JOIN semesters s ON s.id=e.semester_id JOIN courses c ON c.id=s.course_id
            JOIN classrooms cr ON cr.id=e.classroom_id LEFT JOIN faculty f ON f.id=e.invigilator_id"""
        args=[]
        if session['role']=='student':
            if not session.get('student_id'):return jsonify({'error':'Student account is not linked'}),409
            st=db.execute("SELECT semester_id FROM students WHERE id=?",(session['student_id'],)).fetchone(); query+=" WHERE e.semester_id=? AND e.status='published'"; args.append(st['semester_id'])
        elif session['role']=='faculty':
            query+=" WHERE e.invigilator_id=? AND e.status='published'"; args.append(session.get('linked_id'))
        return jsonify(dict_rows(db.execute(query+" ORDER BY e.exam_date,e.start_time",args).fetchall()))
    data=get_json_data()
    try:
        sem=int(data['semester_id']); subj=int(data['subject_id']); room=int(data['classroom_id']); day=data['exam_date']
        start=data['start_time']; duration=int(data.get('duration_minutes',180)); invigilator=data.get('invigilator_id')
        session_name=(data.get('session_name') or 'Examination').strip()
        datetime.strptime(day,'%Y-%m-%d'); datetime.strptime(start,'%H:%M')
        if duration<30 or duration>360:raise ValueError()
        end_time=(datetime.strptime(start,'%H:%M')+timedelta(minutes=duration)).strftime('%H:%M')
    except (KeyError,ValueError,TypeError):return jsonify({'error':'Provide valid semester, subject, room, date, start time and duration'}),400
    subject=db.execute("SELECT id FROM subjects WHERE id=? AND semester_id=?",(subj,sem)).fetchone()
    room_row=db.execute("SELECT capacity FROM classrooms WHERE id=? AND is_active=1",(room,)).fetchone()
    semrow=db.execute("SELECT student_count FROM semesters WHERE id=?",(sem,)).fetchone()
    if not subject or not room_row or not semrow:return jsonify({'error':'Subject, semester or active room was not found'}),400
    if room_row['capacity']<(semrow['student_count'] or 0):return jsonify({'error':'Room capacity is below the semester enrollment'}),409
    if _exam_conflict(db,sem,room,invigilator,day,start,end_time):return jsonify({'error':'Schedule conflicts with a student, room, or invigilator booking'}),409
    try:
        cur=db.execute("""INSERT INTO examinations(session_name,semester_id,subject_id,exam_date,start_time,end_time,classroom_id,invigilator_id)
            VALUES(?,?,?,?,?,?,?,?)""",(session_name,sem,subj,day,start,end_time,room,invigilator)); db.commit()
        return jsonify({'id':cur.lastrowid,'status':'draft','end_time':end_time}),201
    except sqlite3.IntegrityError as exc:return jsonify({'error':str(exc)}),409


@app.route('/api/examinations/generate', methods=['POST'])
@roles_required('admin')
def generate_examinations():
    db=get_db(); data=get_json_data(); session_name=(data.get('session_name') or 'Examination').strip()
    try:
        start_date=datetime.strptime(data['start_date'],'%Y-%m-%d').date(); end_date=datetime.strptime(data['end_date'],'%Y-%m-%d').date()
        duration=int(data.get('duration_minutes',180)); gap=int(data.get('gap_days',1)); start_time=data.get('start_time','09:00')
        datetime.strptime(start_time,'%H:%M')
        if end_date<start_date or (end_date-start_date).days>180 or duration<30 or duration>360 or gap<0:raise ValueError()
    except (KeyError,ValueError,TypeError):return jsonify({'error':'Invalid date range, start time, duration, or gap'}),400
    end_time=(datetime.strptime(start_time,'%H:%M')+timedelta(minutes=duration)).strftime('%H:%M')
    sem_filter=data.get('semester_id'); query="""SELECT sub.id subject_id,sub.semester_id,s.student_count,sub.name FROM subjects sub JOIN semesters s ON s.id=sub.semester_id"""; args=[]
    if sem_filter:query+=" WHERE sub.semester_id=?";args.append(int(sem_filter))
    subjects=db.execute(query+" ORDER BY sub.semester_id,sub.id",args).fetchall()
    rooms=db.execute("SELECT id,capacity FROM classrooms WHERE is_active=1 ORDER BY capacity,id").fetchall()
    faculties=db.execute("SELECT id FROM faculty ORDER BY id").fetchall()
    if not subjects:return jsonify({'error':'No subjects found for the selected semester'}),400
    days=[]; day=start_date
    while day<=end_date:
        if day.weekday()<5:days.append(day.isoformat())
        day+=timedelta(days=1)
    generated=[]; used_semester_dates={}
    for subject in subjects:
        eligible=[r for r in rooms if r['capacity']>=(subject['student_count'] or 0)]
        chosen=None
        for exam_day in days:
            if any(abs((date.fromisoformat(exam_day)-date.fromisoformat(prev)).days)<=gap for prev in used_semester_dates.get(subject['semester_id'],[])):continue
            for room_item in eligible:
                for faculty in faculties or [None]:
                    if not _exam_conflict(db,subject['semester_id'],room_item['id'],faculty['id'] if faculty else None,exam_day,start_time,end_time):
                        chosen=(exam_day,room_item['id'],faculty['id'] if faculty else None);break
                if chosen:break
            if chosen:break
        if not chosen:return jsonify({'error':f"Unable to schedule all exams: no conflict-free date/room for {subject['name']}. Expand the date range or rooms."}),409
        day,room_id,faculty_id=chosen
        cur=db.execute("""INSERT OR IGNORE INTO examinations(session_name,semester_id,subject_id,exam_date,start_time,end_time,classroom_id,invigilator_id)
            VALUES(?,?,?,?,?,?,?,?)""",(session_name,subject['semester_id'],subject['subject_id'],day,start_time,end_time,room_id,faculty_id))
        if cur.rowcount:
            used_semester_dates.setdefault(subject['semester_id'],[]).append(day);generated.append(cur.lastrowid)
    db.commit();return jsonify({'created':len(generated),'examination_ids':generated,'status':'draft'})


@app.route('/api/examinations/<int:exam_id>', methods=['PUT','DELETE'])
@roles_required('admin')
def edit_examination(exam_id):
    db=get_db(); exam=db.execute("SELECT * FROM examinations WHERE id=?",(exam_id,)).fetchone()
    if not exam:return jsonify({'error':'Examination not found'}),404
    if request.method=='DELETE':db.execute("DELETE FROM examinations WHERE id=?",(exam_id,));db.commit();return jsonify({'status':'deleted'})
    data=get_json_data(); status=data.get('status',exam['status'])
    if status not in ('draft','published'):return jsonify({'error':'Invalid publication status'}),400
    start=data.get('start_time',exam['start_time']); end=data.get('end_time',exam['end_time']); day=data.get('exam_date',exam['exam_date'])
    try:room=int(data.get('classroom_id',exam['classroom_id'])); faculty=data.get('invigilator_id',exam['invigilator_id']); faculty=int(faculty) if faculty not in (None,'') else None
    except (ValueError,TypeError):return jsonify({'error':'Invalid room or invigilator'}),400
    try:
        datetime.strptime(day,'%Y-%m-%d'); begin=datetime.strptime(start,'%H:%M'); finish=datetime.strptime(end,'%H:%M')
        room_row=db.execute("SELECT capacity FROM classrooms WHERE id=? AND is_active=1",(room,)).fetchone()
        enrollment=db.execute("SELECT student_count FROM semesters WHERE id=?",(exam['semester_id'],)).fetchone()
        if finish<=begin or not room_row or room_row['capacity']<(enrollment['student_count'] or 0):raise ValueError()
    except (ValueError,TypeError):return jsonify({'error':'Provide valid dates, times, and a room large enough for enrollment'}),400
    if _exam_conflict(db,exam['semester_id'],room,faculty,day,start,end,exam_id):return jsonify({'error':'Schedule conflicts with a student, room, or invigilator booking'}),409
    db.execute("UPDATE examinations SET exam_date=?,start_time=?,end_time=?,classroom_id=?,invigilator_id=?,status=? WHERE id=?",(day,start,end,room,faculty,status,exam_id));db.commit()
    if status=='published' and exam['status']!='published':
        users=db.execute("SELECT id FROM users WHERE role='student' AND linked_id=?",(exam['semester_id'],)).fetchall()
        title=db.execute("SELECT name FROM subjects WHERE id=?",(exam['subject_id'],)).fetchone()['name']
        for user in users:db.execute("INSERT INTO notifications(user_type,user_id,message) VALUES('student',?,?)",(user['id'],f"Examination published: {title} on {day} at {start}."))
        db.commit()
    return jsonify({'status':status})


@app.route('/api/faculty/assignments', methods=['GET','POST'])
@roles_required('admin','faculty','student')
def assignments_api():
    db=get_db()
    if request.method=='POST':
        if session['role'] not in ('faculty','admin'):return jsonify({'error':'Forbidden'}),403
        data=get_json_data(); subject=int(data.get('subject_id',0)); title=(data.get('title') or '').strip(); due=data.get('due_date','')
        try:datetime.strptime(due,'%Y-%m-%d')
        except ValueError:return jsonify({'error':'A valid due date is required'}),400
        authorized=db.execute("SELECT 1 FROM faculty_subjects WHERE faculty_id=? AND subject_id=?",(session.get('linked_id'),subject)).fetchone()
        if session['role']=='faculty' and not authorized:return jsonify({'error':'You are not assigned to this subject'}),403
        cur=db.execute("INSERT INTO assignments(subject_id,title,description,due_date,created_by) VALUES(?,?,?,?,?)",(subject,title,(data.get('description') or '')[:4000],due,session.get('linked_id') if session['role']=='faculty' else None));db.commit()
        semester=db.execute("SELECT semester_id FROM subjects WHERE id=?",(subject,)).fetchone()
        users=db.execute("SELECT id FROM users WHERE role='student' AND linked_id=?",(semester['semester_id'],)).fetchall()
        for user in users:db.execute("INSERT INTO notifications(user_type,user_id,message) VALUES('student',?,?)",(user['id'],f"New assignment: {title} due {due}."))
        db.commit()
        return jsonify({'id':cur.lastrowid}),201
    if session['role']=='student':
        st=_current_student(db)
        if not st:return jsonify({'error':'Student account is not linked'}),409
        rows=db.execute("SELECT a.*,sub.name subject_name,sub.code subject_code FROM assignments a JOIN subjects sub ON sub.id=a.subject_id WHERE sub.semester_id=? ORDER BY a.due_date",(st['semester_id'],)).fetchall()
    elif session['role']=='faculty':
        rows=db.execute("SELECT a.*,sub.name subject_name,sub.code subject_code FROM assignments a JOIN subjects sub ON sub.id=a.subject_id WHERE a.created_by=? ORDER BY a.due_date",(session['linked_id'],)).fetchall()
    else:rows=db.execute("SELECT a.*,sub.name subject_name,sub.code subject_code FROM assignments a JOIN subjects sub ON sub.id=a.subject_id ORDER BY a.due_date").fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/faculty/marks', methods=['GET','POST'])
@roles_required('admin','faculty')
def marks_api():
    db=get_db()
    if request.method=='POST':
        data=get_json_data()
        try:student_id=int(data['student_id']);subject_id=int(data['subject_id']);marks=float(data['marks']);maximum=float(data['max_marks']);assessment=(data['assessment_name'] or '').strip()
        except (KeyError,ValueError,TypeError):return jsonify({'error':'Invalid mark details'}),400
        stu=db.execute("SELECT semester_id FROM students WHERE id=?",(student_id,)).fetchone()
        subj=db.execute("SELECT semester_id FROM subjects WHERE id=?",(subject_id,)).fetchone()
        allowed=db.execute("SELECT 1 FROM faculty_subjects WHERE faculty_id=? AND subject_id=?",(session.get('linked_id'),subject_id)).fetchone()
        if not stu or not subj or stu['semester_id']!=subj['semester_id']:return jsonify({'error':'Student and subject must belong to the same semester'}),400
        if session['role']=='faculty' and not allowed:return jsonify({'error':'You are not assigned to this subject'}),403
        if not assessment or marks<0 or maximum<=0 or marks>maximum:return jsonify({'error':'Marks must be between zero and maximum marks'}),400
        db.execute("""INSERT INTO internal_marks(student_id,subject_id,assessment_name,marks,max_marks,recorded_by) VALUES(?,?,?,?,?,?)
            ON CONFLICT(student_id,subject_id,assessment_name) DO UPDATE SET marks=excluded.marks,max_marks=excluded.max_marks,recorded_by=excluded.recorded_by""",
            (student_id,subject_id,assessment,marks,maximum,session.get('linked_id') if session['role']=='faculty' else None));db.commit();return jsonify({'status':'saved'})
    if session['role']=='faculty':
        rows=db.execute("SELECT m.*,st.name student_name,sub.name subject_name FROM internal_marks m JOIN students st ON st.id=m.student_id JOIN subjects sub ON sub.id=m.subject_id WHERE m.recorded_by=? ORDER BY m.created_at DESC",(session['linked_id'],)).fetchall()
    else:rows=db.execute("SELECT m.*,st.name student_name,sub.name subject_name FROM internal_marks m JOIN students st ON st.id=m.student_id JOIN subjects sub ON sub.id=m.subject_id ORDER BY m.created_at DESC").fetchall()
    return jsonify(dict_rows(rows))


@app.route('/api/faculty/students')
@roles_required('admin','faculty')
def faculty_students():
    db=get_db(); query="""SELECT st.id,st.name,st.student_number,st.semester_id,sub.id subject_id,sub.name subject_name,sub.code subject_code
        FROM students st JOIN subjects sub ON sub.semester_id=st.semester_id""";args=[]
    if session['role']=='faculty':
        query+=" WHERE sub.id IN (SELECT subject_id FROM faculty_subjects WHERE faculty_id=?)";args.append(session.get('linked_id'))
    return jsonify(dict_rows(db.execute(query+" ORDER BY st.name,sub.name",args).fetchall()))


# ─── Main ────────────────────────────────────────────────────────────

if __name__ == '__main__':
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    init_db()
    app.run(debug=True, port=5000)
