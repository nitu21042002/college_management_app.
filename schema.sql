-- College Management System : SQLite schema
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin','teacher','student','parent')),
    full_name     TEXT NOT NULL,
    email         TEXT,
    phone         TEXT,
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS departments (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS teachers (
    user_id       INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    dept_id       INTEGER NOT NULL REFERENCES departments(id),
    designation   TEXT,
    qualification TEXT
);

CREATE TABLE IF NOT EXISTS parents (
    user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    occupation TEXT,
    address    TEXT
);

CREATE TABLE IF NOT EXISTS students (
    user_id        INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    roll_no        TEXT NOT NULL UNIQUE,
    dept_id        INTEGER NOT NULL REFERENCES departments(id),
    semester       INTEGER NOT NULL,
    parent_id      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    admission_year INTEGER,
    dob            TEXT,
    gender         TEXT,
    address        TEXT
);

CREATE TABLE IF NOT EXISTS courses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    code       TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    dept_id    INTEGER NOT NULL REFERENCES departments(id),
    semester   INTEGER NOT NULL,
    credits    INTEGER NOT NULL DEFAULT 3,
    teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS attendance (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(user_id) ON DELETE CASCADE,
    course_id  INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    date       TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('Present','Absent','Late')),
    UNIQUE (student_id, course_id, date)
);

CREATE TABLE IF NOT EXISTS marks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(user_id) ON DELETE CASCADE,
    course_id  INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    exam_type  TEXT NOT NULL,
    marks      REAL NOT NULL,
    max_marks  REAL NOT NULL,
    UNIQUE (student_id, course_id, exam_type)
);

CREATE TABLE IF NOT EXISTS fees (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id   INTEGER NOT NULL REFERENCES students(user_id) ON DELETE CASCADE,
    description  TEXT NOT NULL,
    amount       REAL NOT NULL,
    paid         REAL NOT NULL DEFAULT 0,
    due_date     TEXT NOT NULL,
    last_paid_on TEXT
);

CREATE TABLE IF NOT EXISTS notices (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    title     TEXT NOT NULL,
    body      TEXT NOT NULL,
    audience  TEXT NOT NULL DEFAULT 'all' CHECK (audience IN ('all','student','teacher','parent')),
    posted_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    posted_on TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS assignments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id   INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    description TEXT,
    due_date    TEXT NOT NULL,
    created_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_on  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS timetable (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id  INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    day        TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time   TEXT NOT NULL,
    room       TEXT
);

CREATE TABLE IF NOT EXISTS remarks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(user_id) ON DELETE CASCADE,
    teacher_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    category   TEXT NOT NULL DEFAULT 'General' CHECK (category IN ('Positive','Concern','General')),
    remark     TEXT NOT NULL,
    created_on TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS leave_requests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(user_id) ON DELETE CASCADE,
    from_date  TEXT NOT NULL,
    to_date    TEXT NOT NULL,
    reason     TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending','Approved','Rejected')),
    applied_on TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_att_student ON attendance(student_id);
CREATE INDEX IF NOT EXISTS idx_att_course  ON attendance(course_id, date);
CREATE INDEX IF NOT EXISTS idx_marks_stud  ON marks(student_id);
CREATE INDEX IF NOT EXISTS idx_fees_stud   ON fees(student_id);
CREATE INDEX IF NOT EXISTS idx_students_dept ON students(dept_id, semester);
