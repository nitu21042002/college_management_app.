"""Small demo data: 2 teachers, 6 students, 4 parents.

Usage:  python seed.py           -> create DB if it does not exist
        python seed.py --reset   -> wipe and re-create
"""
import os
import sqlite3
import sys
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

import config
from db import init_db

DEPTS = [("CSE", "Computer Science & Engineering"), ("BBA", "Business Administration")]

COURSES = {
    "CSE": ["Programming in C", "Database Management Systems", "Data Structures"],
    "BBA": ["Principles of Management", "Financial Accounting", "Business Statistics"],
}

# (name, dept, designation, qualification)
TEACHERS = [
    ("Dr. Anita Sharma", "CSE", "Professor", "Ph.D. Computer Science"),
    ("Prof. Rahul Verma", "BBA", "Associate Professor", "MBA, NET"),
]

# (name, dept, semester, gender, parent_number)
STUDENTS = [
    ("Aarav Patel", "CSE", 3, "Male", 1),
    ("Diya Patel", "CSE", 3, "Female", 1),
    ("Rohan Mehta", "CSE", 3, "Male", 2),
    ("Ananya Iyer", "BBA", 3, "Female", 3),
    ("Kunal Joshi", "BBA", 3, "Male", 4),
    ("Sneha Nair", "BBA", 3, "Female", 4),
]

# (name, occupation)
PARENTS = [
    ("Mr. Suresh Patel", "Business"),
    ("Mrs. Kavita Mehta", "Teacher"),
    ("Mr. Venkat Iyer", "Engineer"),
    ("Mrs. Meena Joshi", "Doctor"),
]

# Fixed marks per student (Unit Test 1 out of 25, Unit Test 2 out of 25, Final out of 50)
MARKS = [(21, 22, 41), (18, 19, 35), (23, 24, 46), (15, 17, 30), (20, 21, 39), (12, 14, 26)]


def seed(path=None):
    path = path or config.DB_PATH
    init_db(path)
    con = sqlite3.connect(path)
    cur = con.cursor()
    pw = {r: generate_password_hash(r + "123") for r in ["admin", "teacher", "student", "parent"]}
    today = date.today()

    def add_user(username, role, name, email=None, phone=None):
        cur.execute("INSERT INTO users(username,password_hash,role,full_name,email,phone) VALUES (?,?,?,?,?,?)",
                    (username, pw[role], role, name, email, phone))
        return cur.lastrowid

    admin_id = add_user("admin", "admin", "College Administrator", "admin@college.edu", "9800000000")

    dept_id = {}
    for code, name in DEPTS:
        cur.execute("INSERT INTO departments(code,name) VALUES (?,?)", (code, name))
        dept_id[code] = cur.lastrowid

    teacher_of = {}
    for i, (name, dept, desig, qual) in enumerate(TEACHERS, 1):
        uid = add_user(f"teacher{i}", "teacher", name, f"teacher{i}@college.edu", f"98000000{i:02d}")
        cur.execute("INSERT INTO teachers VALUES (?,?,?,?)", (uid, dept_id[dept], desig, qual))
        teacher_of[dept] = uid

    course_ids = {}  # dept -> list of course ids (all semester 3)
    for dept, names in COURSES.items():
        course_ids[dept] = []
        for j, cname in enumerate(names, 1):
            cur.execute("INSERT INTO courses(code,name,dept_id,semester,credits,teacher_id) VALUES (?,?,?,?,?,?)",
                        (f"{dept}3{j:02d}", cname, dept_id[dept], 3, 4 if j <= 2 else 3, teacher_of[dept]))
            course_ids[dept].append(cur.lastrowid)

    parent_uid = {}
    for i, (name, occ) in enumerate(PARENTS, 1):
        uid = add_user(f"parent{i}", "parent", name, f"parent{i}@mail.com", f"97000000{i:02d}")
        cur.execute("INSERT INTO parents VALUES (?,?,?)", (uid, occ, "Thane, Mumbai"))
        parent_uid[i] = uid

    students = []  # (uid, dept)
    for i, (name, dept, sem, gender, pnum) in enumerate(STUDENTS, 1):
        uid = add_user(f"student{i}", "student", name, f"student{i}@college.edu", f"96000000{i:02d}")
        cur.execute("INSERT INTO students VALUES (?,?,?,?,?,?,?,?,?)",
                    (uid, f"{dept}24{i:03d}", dept_id[dept], sem, parent_uid[pnum], 2024,
                     f"2005-0{i}-1{i}", gender, "Thane, Mumbai"))
        students.append((uid, dept))

    # attendance (last 10 weekdays) and marks, all fixed numbers, no randomness
    days, d = [], today
    while len(days) < 10:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)

    for idx, (uid, dept) in enumerate(students):
        for cid in course_ids[dept]:
            for k, day in enumerate(days):
                absent = (k + idx) % 7 == 0
                cur.execute("INSERT INTO attendance(student_id,course_id,date,status) VALUES (?,?,?,?)",
                            (uid, cid, day.isoformat(), "Absent" if absent else "Present"))
            for (ex, mx), m in zip(config.EXAMS, MARKS[idx]):
                cur.execute("INSERT INTO marks(student_id,course_id,exam_type,marks,max_marks) VALUES (?,?,?,?,?)",
                            (uid, cid, ex, m, mx))
        for desc, amt, paid, off in [("Tuition Fee", 45000, 45000 if idx % 2 == 0 else 20000, -30),
                                     ("Exam Fee", 3000, 3000, -10)]:
            cur.execute("INSERT INTO fees(student_id,description,amount,paid,due_date,last_paid_on) VALUES (?,?,?,?,?,?)",
                        (uid, desc, amt, paid, (today + timedelta(days=off)).isoformat(),
                         (today - timedelta(days=5)).isoformat() if paid else None))

    # timetable: Monday to Friday, one slot per course
    for dept, cids in course_ids.items():
        for di, day in enumerate(config.DAYS[:5]):
            cid = cids[di % 3]
            cur.execute("INSERT INTO timetable(course_id,day,start_time,end_time,room) VALUES (?,?,?,?,?)",
                        (cid, day, "09:00", "10:00", "A-101" if dept == "CSE" else "B-201"))

    # two notices
    for t, b, a in [
        ("Welcome", "Welcome to the new semester.", "all"),
        ("Attendance policy", "A minimum of 75% attendance is needed for the final exams.", "all"),
    ]:
        cur.execute("INSERT INTO notices(title,body,audience,posted_by,posted_on) VALUES (?,?,?,?,?)",
                    (t, b, a, admin_id, today.isoformat()))

    con.commit()
    con.close()


if __name__ == "__main__":
    if "--reset" in sys.argv and os.path.exists(config.DB_PATH):
        os.remove(config.DB_PATH)
    if os.path.exists(config.DB_PATH):
        print("Database already exists. Use --reset to rebuild.")
    else:
        seed()
        print("Database created with demo data ->", config.DB_PATH)