-- ============================================================
-- Smart Classroom Timetable Scheduler - Database Schema
-- Compatible with SQL Server and SQLite
-- ============================================================

-- Departments
CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    code TEXT NOT NULL UNIQUE,
    head_of_department TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Courses / Programs
CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    department_id INTEGER NOT NULL,
    semester_count INTEGER DEFAULT 8,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (department_id) REFERENCES departments(id)
);

-- Semesters
CREATE TABLE IF NOT EXISTS semesters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id INTEGER NOT NULL,
    semester_number INTEGER NOT NULL,
    academic_year TEXT NOT NULL,
    student_count INTEGER DEFAULT 0,
    FOREIGN KEY (course_id) REFERENCES courses(id),
    UNIQUE(course_id, semester_number, academic_year)
);

-- Subjects
CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    semester_id INTEGER NOT NULL,
    lectures_per_week INTEGER DEFAULT 3,
    is_lab INTEGER DEFAULT 0,
    priority INTEGER DEFAULT 5,  -- 1=highest, 10=lowest
    FOREIGN KEY (semester_id) REFERENCES semesters(id)
);

-- Faculty
CREATE TABLE IF NOT EXISTS faculty (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT UNIQUE,
    department_id INTEGER NOT NULL,
    designation TEXT,
    max_hours_per_day INTEGER DEFAULT 6,
    max_hours_per_week INTEGER DEFAULT 25,
    password_hash TEXT DEFAULT 'default',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (department_id) REFERENCES departments(id)
);

-- Faculty-Subject mapping
CREATE TABLE IF NOT EXISTS faculty_subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    faculty_id INTEGER NOT NULL,
    subject_id INTEGER NOT NULL,
    preference_score INTEGER DEFAULT 5,  -- 1-10 preference
    FOREIGN KEY (faculty_id) REFERENCES faculty(id),
    FOREIGN KEY (subject_id) REFERENCES subjects(id),
    UNIQUE(faculty_id, subject_id)
);

-- Faculty availability
CREATE TABLE IF NOT EXISTS faculty_availability (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    faculty_id INTEGER NOT NULL,
    day_of_week INTEGER NOT NULL,  -- 0=Mon, 1=Tue, ..., 4=Fri
    timeslot_id INTEGER NOT NULL,
    is_available INTEGER DEFAULT 1,
    FOREIGN KEY (faculty_id) REFERENCES faculty(id),
    FOREIGN KEY (timeslot_id) REFERENCES timeslots(id)
);

-- Classrooms
CREATE TABLE IF NOT EXISTS classrooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    building TEXT,
    floor INTEGER,
    capacity INTEGER NOT NULL,
    room_type TEXT DEFAULT 'lecture',  -- lecture, lab, seminar
    has_projector INTEGER DEFAULT 1,
    has_ac INTEGER DEFAULT 0,
    is_active INTEGER DEFAULT 1
);

-- Time slots
CREATE TABLE IF NOT EXISTS timeslots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_number INTEGER NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    is_break INTEGER DEFAULT 0,
    label TEXT
);

-- Generated Timetable entries
CREATE TABLE IF NOT EXISTS timetable_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timetable_version INTEGER NOT NULL,
    semester_id INTEGER NOT NULL,
    subject_id INTEGER NOT NULL,
    faculty_id INTEGER NOT NULL,
    classroom_id INTEGER NOT NULL,
    day_of_week INTEGER NOT NULL,  -- 0=Mon..4=Fri
    timeslot_id INTEGER NOT NULL,
    is_locked INTEGER DEFAULT 0,  -- manually locked entries
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (semester_id) REFERENCES semesters(id),
    FOREIGN KEY (subject_id) REFERENCES subjects(id),
    FOREIGN KEY (faculty_id) REFERENCES faculty(id),
    FOREIGN KEY (classroom_id) REFERENCES classrooms(id),
    FOREIGN KEY (timeslot_id) REFERENCES timeslots(id)
);

-- Historical timetables for ML training
CREATE TABLE IF NOT EXISTS timetable_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    semester_id INTEGER,
    subject_id INTEGER,
    faculty_id INTEGER,
    classroom_id INTEGER,
    day_of_week INTEGER,
    timeslot_id INTEGER,
    academic_year TEXT,
    fitness_score REAL,
    student_feedback_score REAL,
    conflict_count INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Swap requests from faculty
CREATE TABLE IF NOT EXISTS swap_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    faculty_id INTEGER NOT NULL,
    entry_id INTEGER NOT NULL,
    requested_day INTEGER,
    requested_timeslot_id INTEGER,
    reason TEXT,
    status TEXT DEFAULT 'pending',  -- pending, approved, rejected
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (faculty_id) REFERENCES faculty(id),
    FOREIGN KEY (entry_id) REFERENCES timetable_entries(id)
);

-- Students assigned to semesters
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    semester_id INTEGER NOT NULL,
    student_number TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    FOREIGN KEY (semester_id) REFERENCES semesters(id)
);

-- Daily attendance recorded by faculty for scheduled classes
CREATE TABLE IF NOT EXISTS attendance_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    attendance_date TEXT NOT NULL,
    student_number TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'present',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (entry_id) REFERENCES timetable_entries(id),
    UNIQUE(entry_id, attendance_date, student_number)
);

-- Notifications
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_type TEXT NOT NULL,  -- admin, faculty, student
    user_id INTEGER,
    message TEXT NOT NULL,
    is_read INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- System users (admin login)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin',  -- admin, faculty, student
    linked_id INTEGER,  -- faculty.id or semester.id
    student_id INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Academic services. Kept additive so existing attendance and timetable data remains intact.
CREATE TABLE IF NOT EXISTS internal_marks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    subject_id INTEGER NOT NULL,
    assessment_name TEXT NOT NULL,
    marks REAL NOT NULL CHECK(marks >= 0),
    max_marks REAL NOT NULL CHECK(max_marks > 0),
    recorded_by INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(student_id, subject_id, assessment_name),
    FOREIGN KEY(student_id) REFERENCES students(id),
    FOREIGN KEY(subject_id) REFERENCES subjects(id),
    FOREIGN KEY(recorded_by) REFERENCES faculty(id)
);
CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    due_date TEXT NOT NULL,
    created_by INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(subject_id) REFERENCES subjects(id),
    FOREIGN KEY(created_by) REFERENCES faculty(id)
);
CREATE TABLE IF NOT EXISTS examinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_name TEXT NOT NULL,
    semester_id INTEGER NOT NULL,
    subject_id INTEGER NOT NULL,
    exam_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    classroom_id INTEGER NOT NULL,
    invigilator_id INTEGER,
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(semester_id) REFERENCES semesters(id),
    FOREIGN KEY(subject_id) REFERENCES subjects(id),
    FOREIGN KEY(classroom_id) REFERENCES classrooms(id),
    FOREIGN KEY(invigilator_id) REFERENCES faculty(id),
    UNIQUE(session_name, semester_id, subject_id)
);
CREATE TABLE IF NOT EXISTS support_tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    subject TEXT NOT NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','In Progress','Resolved','Rejected')),
    assigned_to INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(student_id) REFERENCES students(id),
    FOREIGN KEY(assigned_to) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS support_replies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    message TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(ticket_id) REFERENCES support_tickets(id) ON DELETE CASCADE,
    FOREIGN KEY(user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS leave_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','Approved','Rejected')),
    reviewed_by INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(student_id) REFERENCES students(id),
    FOREIGN KEY(reviewed_by) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS chatbot_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS chatbot_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
    message TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(conversation_id) REFERENCES chatbot_conversations(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_attendance_student_date ON attendance_records(student_number, attendance_date);
CREATE INDEX IF NOT EXISTS idx_exams_semester_date ON examinations(semester_id, exam_date, start_time);
CREATE INDEX IF NOT EXISTS idx_notifications_user_unread ON notifications(user_type, user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_internal_marks_student ON internal_marks(student_id, created_at);
CREATE INDEX IF NOT EXISTS idx_assignments_subject_due ON assignments(subject_id, due_date);
CREATE INDEX IF NOT EXISTS idx_support_tickets_student ON support_tickets(student_id, status);
CREATE INDEX IF NOT EXISTS idx_chatbot_messages_conversation ON chatbot_messages(conversation_id, id);
CREATE INDEX IF NOT EXISTS idx_leave_requests_student ON leave_requests(student_id, status);

-- ML model metadata
CREATE TABLE IF NOT EXISTS ml_models (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_name TEXT NOT NULL,
    model_type TEXT NOT NULL,
    accuracy REAL,
    trained_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    model_path TEXT,
    parameters TEXT  -- JSON string of hyperparameters
);

-- Analytics / logs
CREATE TABLE IF NOT EXISTS generation_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timetable_version INTEGER,
    algorithm_used TEXT,
    fitness_score REAL,
    conflicts_resolved INTEGER,
    generation_time_seconds REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
