# College Management System

A role-based college portal built with **Python (Flask)**, **HTML/CSS**, **SQL (SQLite)** and the data libraries
**pandas, numpy, matplotlib and seaborn**. Four separate logins — **Admin, Teacher, Student, Parent** — each with its own dashboard.

## Quick start

```bash
cd College_Management_System
python -m venv venv
venv\Scripts\activate          # Windows      (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5000**. On first run the database (`instance/college.db`) is created and filled with demo data
(4 departments, 8 teachers, 40 students, 38 parents, 32 courses, 6 weeks of attendance, exam marks, fees, notices).
To rebuild the demo data at any time: `python seed.py --reset`.

## Demo logins (choose the role tab on the login page)

| Role    | Username            | Password     |
|---------|---------------------|--------------|
| Admin   | `admin`             | `admin123`   |
| Teacher | `teacher1`–`teacher8` | `teacher123` |
| Student | `student1`–`student40` | `student123` |
| Parent  | `parent1`–`parent38`  | `parent123`  |

`parent1` has two children, so you can try the child switcher.

## Features by login

**Admin** — dashboard with college-wide KPIs and charts · add / edit / delete / deactivate students, teachers, parents ·
link parents to students · courses and teacher assignment · timetable builder · fee management and payment recording ·
approve / reject student leave · post notices to everyone or a single role · reports & analytics (department × semester heatmap,
attendance-vs-score regression, grade distribution, top students, at-risk list) · CSV exports · reset any password.

**Teacher** — dashboard (today's classes, low-attendance count, upcoming assignments) · mark attendance (present / late / absent,
editable per date) · enter marks per exam with validation · course analytics (score histogram, box plot per exam, attendance chart,
per-student table, CSV download) · post assignments · write remarks visible to student and parent · own timetable · notices to students / parents.

**Student** — dashboard (attendance %, average, SGPA, fees due, charts) · attendance by course + trend · results with grades ·
fees (demo pay) · timetable · assignments · teacher remarks · leave application · printable report card · notices.

**Parent** — same view for each linked child (with a child switcher): attendance alerts, results, fees with online payment (demo),
timetable, assignments, teacher remarks, leave status, report card, notices.

## Project layout

```
app.py            Flask app factory, navigation per role, error pages
config.py         College name, exam structure, attendance minimum
db.py             SQLite helpers (+ pandas read_sql helper)
schema.sql        All tables, constraints and indexes (SQL)
seed.py           Demo data generator (numpy)
analytics.py      pandas/numpy calculations + seaborn/matplotlib charts (returned as inline PNGs)
utils.py          Login/role decorators, CSRF protection, grading
routes/           auth.py, admin.py, teacher.py, student.py, parent.py, portal.py (pages shared by student + parent)
templates/        Jinja2 HTML (admin/, teacher/, portal/, shared/)
static/css/       style.css
tests/            smoke_test.py – logs in as every role and opens every page
```

## Notes

- **Grading:** O ≥90, A+ ≥80, A ≥70, B ≥60, C ≥50, P ≥40, F <40. SGPA is credit-weighted. Each course = Unit Test 1 (25) + Unit Test 2 (25) + Final (50).
- **Attendance:** "Late" counts as present. Below 75 % (change in `config.py`) triggers alerts.
- **Security:** passwords are hashed (werkzeug), every form has a CSRF token, every query is parameterised, and each page is restricted by role
  (a teacher can only touch their own courses; a parent can only see their own children).
- **Payments are a demo** – no real gateway is connected.
- For a real deployment, set a `SECRET_KEY` environment variable, run behind a production server (e.g. `gunicorn app:app`) and change all demo passwords.
- Run the tests with `python tests/smoke_test.py` (uses a temporary database).
