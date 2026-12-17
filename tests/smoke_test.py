"""End-to-end smoke test: logs in as each role and opens every page. Run: python tests/smoke_test.py"""
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402

tmp = tempfile.mkdtemp()
config.DB_PATH = os.path.join(tmp, "test.db")          # never touch the real database
from app import app  # noqa: E402

app.config["TESTING"] = True
import sqlite3  # noqa: E402
_q = lambda sql: sqlite3.connect(config.DB_PATH).execute(sql).fetchall()
SID = _q("SELECT user_id FROM students ORDER BY user_id")[0][0]
KIDS = [r[0] for r in _q("SELECT user_id FROM students WHERE parent_id=(SELECT id FROM users WHERE username='parent1') ORDER BY user_id")]
FOREIGN = _q("SELECT user_id, (SELECT full_name FROM users WHERE id=user_id) FROM students WHERE parent_id!=(SELECT id FROM users WHERE username='parent1') LIMIT 1")[0]
fails = []


def token(c, url="/login"):
    return re.search(r'name="_csrf" value="(\w+)"', c.get(url).get_data(as_text=True)).group(1)


def login(role, user, pw):
    c = app.test_client()
    r = c.post("/login", data={"_csrf": token(c), "role": role, "username": user, "password": pw})
    assert r.status_code == 302, f"login failed for {user}"
    return c


def check(c, url, label=None, status=200):
    r = c.get(url, follow_redirects=True)
    ok = r.status_code == status and b"Traceback" not in r.data
    print(("ok   " if ok else "FAIL ") + f"{r.status_code} {url}")
    if not ok:
        fails.append(url)
    return r


def post(c, url, data, page):
    data["_csrf"] = token(c, page)
    r = c.post(url, data=data, follow_redirects=True)
    ok = r.status_code == 200
    print(("ok   " if ok else "FAIL ") + f"POST {url}")
    if not ok:
        fails.append("POST " + url)
    return r.get_data(as_text=True)


# ---------- wrong role / password / CSRF
c = app.test_client()
assert app.test_client().post("/login", data={"username": "admin", "password": "admin123"}).status_code == 400, "CSRF not enforced"
r = c.post("/login", data={"_csrf": token(c), "role": "student", "username": "admin", "password": "admin123"})
assert b"Invalid username" in r.data, "role mismatch must fail"
print("ok   auth negative tests")

# ---------- admin
a = login("admin", "admin", "admin123")
for u in ["/admin/dashboard", "/admin/students", "/admin/students?q=a&dept=1&sem=1", "/admin/students/new", f"/admin/students/{SID}", f"/admin/students/{SID}/edit",
          "/admin/teachers", "/admin/teachers/new", "/admin/teachers/2/edit", "/admin/parents", "/admin/parents/new",
          "/admin/courses", "/admin/timetable", "/admin/timetable?dept=2&sem=3", "/admin/fees", "/admin/fees?status=pending",
          "/admin/leaves", "/admin/notices", "/admin/reports", "/admin/reports/students.csv", "/admin/reports/attendance.csv",
          "/admin/reports/results.csv", "/profile"]:
    check(a, u)
check(a, "/teacher/dashboard", status=403)
t = post(a, "/admin/students/new", {"full_name": "Test Student", "username": "newstu", "password": "", "roll_no": "T001", "dept_id": "1", "semester": "1",
                                    "parent_id": "", "gender": "Male"}, "/admin/students/new")
assert "Student saved" in t, "student create failed"
n = post(a, "/admin/notices", {"title": "Hello", "body": "World", "audience": "all"}, "/admin/notices")
assert "Notice published" in n
post(a, "/admin/leaves", {"id": "1", "decision": "Approved"}, "/admin/leaves")
# duplicate roll number must not leave an orphan user behind
d = post(a, "/admin/students/new", {"full_name": "Dup", "username": "dupstu", "roll_no": "T001", "dept_id": "1", "semester": "1"}, "/admin/students/new")
assert "already exists" in d
# new student can log in with the default password
login("student", "newstu", "student123")
print("ok   admin create/duplicate/login")

# ---------- teacher
tc = login("teacher", "teacher1", "teacher123")
for u in ["/teacher/dashboard", "/teacher/courses", "/teacher/courses/1", "/teacher/courses/1/export.csv", "/teacher/attendance", "/teacher/attendance?course_id=1&date=2020-01-01",
          "/teacher/marks", "/teacher/marks?course_id=1&exam=Final+Exam", "/teacher/assignments", "/teacher/students", "/teacher/timetable", "/teacher/notices"]:
    check(tc, u)
check(tc, "/teacher/courses/9", status=403)          # someone else's course
check(tc, "/admin/dashboard", status=403)
post(tc, "/teacher/attendance", {"course_id": "1", "date": "2020-01-01", f"s{SID}": "Absent"}, "/teacher/attendance")
post(tc, "/teacher/marks", {"course_id": "1", "exam": "Unit Test 1", f"s{SID}": "99"}, "/teacher/marks")  # 99 > max 25 -> skipped, not a crash
print("ok   teacher actions")

# ---------- student
s = login("student", "student1", "student123")
for u in ["/student/dashboard", "/student/attendance", "/student/results", "/student/fees", "/student/timetable", "/student/assignments",
          "/student/remarks", "/student/leaves", "/student/report-card", "/student/notices"]:
    check(s, u)
check(s, "/teacher/dashboard", status=403)
check(s, "/parent/dashboard", status=403)
post(s, "/student/leaves", {"from_date": "2030-01-01", "to_date": "2030-01-02", "reason": "test"}, "/student/leaves")

# ---------- parent (parent1 has 2 children)
p = login("parent", "parent1", "parent123")
for u in ["/parent/dashboard", f"/parent/dashboard?child={KIDS[1]}", "/parent/attendance", "/parent/results", "/parent/fees", "/parent/timetable",
          "/parent/assignments", "/parent/remarks", "/parent/leaves", "/parent/report-card", "/parent/notices"]:
    check(p, u)
# a parent must never see a child that is not theirs
assert len(KIDS) == 2
html = p.get(f"/parent/dashboard?child={FOREIGN[0]}").get_data(as_text=True)
assert "Viewing child" in html and FOREIGN[1] not in html, "parent saw a child that is not theirs!"
print("ok   parent isolation (foreign child id falls back to own child)")

shutil.rmtree(tmp)
print("\nALL PASSED" if not fails else f"\nFAILED: {fails}")
sys.exit(1 if fails else 0)
