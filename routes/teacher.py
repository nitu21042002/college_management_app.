"""Teacher dashboard: courses, attendance, marks, assignments, remarks, notices."""
import io
from datetime import date

import pandas as pd
from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   send_file, url_for)

import analytics as an
import config
import db
from routes.portal import grid
from utils import clean, login_required

bp = Blueprint("teacher", __name__, url_prefix="/teacher")
guard = login_required("teacher")


def my_courses():
    return db.query("""SELECT c.*, d.code AS dept FROM courses c JOIN departments d ON d.id=c.dept_id
                       WHERE c.teacher_id=? ORDER BY c.semester, c.code""", (g.user["id"],))


def own_course(cid):
    c = db.query("SELECT c.*, d.code AS dept FROM courses c JOIN departments d ON d.id=c.dept_id "
                 "WHERE c.id=? AND c.teacher_id=?", (cid, g.user["id"]), one=True)
    if not c:
        abort(403)
    return c


def course_students(c):
    return db.query("""SELECT s.user_id, s.roll_no, u.full_name FROM students s JOIN users u ON u.id=s.user_id
                       WHERE s.dept_id=? AND s.semester=? AND u.active=1 ORDER BY s.roll_no""", (c["dept_id"], c["semester"]))


@bp.route("/dashboard")
@guard
def dashboard():
    courses = my_courses()
    n_students = db.query("""SELECT COUNT(DISTINCT s.user_id) n FROM students s JOIN courses c
                             ON c.dept_id=s.dept_id AND c.semester=s.semester WHERE c.teacher_id=?""", (g.user["id"],), one=True)["n"]
    day = date.today().strftime("%A")
    today = db.query("""SELECT t.*, c.name AS course, c.code FROM timetable t JOIN courses c ON c.id=t.course_id
                        WHERE c.teacher_id=? AND t.day=? ORDER BY t.start_time""", (g.user["id"], day))
    att = an.attendance_pct("WHERE a.course_id IN (SELECT id FROM courses WHERE teacher_id=?)", (g.user["id"],))
    low = int((att.groupby("student_id")[["present", "total"]].sum().eval("present/total*100") < config.MIN_ATTENDANCE).sum()) if not att.empty else 0
    notices = db.query("SELECT * FROM notices WHERE audience IN ('all','teacher') ORDER BY posted_on DESC, id DESC LIMIT 4")
    upcoming = db.query("""SELECT a.*, c.name AS course FROM assignments a JOIN courses c ON c.id=a.course_id
                           WHERE c.teacher_id=? AND a.due_date>=? ORDER BY a.due_date LIMIT 5""", (g.user["id"], date.today().isoformat()))
    return render_template("teacher/dashboard.html", courses=courses, n_students=n_students, today_classes=today, day=day,
                           low=low, notices=notices, upcoming=upcoming, chart=an.chart_teacher_courses(g.user["id"]))


@bp.route("/courses")
@guard
def courses():
    return render_template("teacher/courses.html", courses=my_courses())


@bp.route("/courses/<int:cid>")
@guard
def course(cid):
    c = own_course(cid)
    studs = course_students(c)
    att = an.attendance_pct("WHERE a.course_id=?", (cid,)).set_index("student_id")
    res = an.course_results(an.marks_df("WHERE m.course_id=?", (cid,))).set_index("student_id")
    rows = []
    for s in studs:
        a = att.loc[s["user_id"]] if s["user_id"] in att.index else None
        r = res.loc[s["user_id"]] if s["user_id"] in res.index else None
        rows.append({**dict(s), "att": None if a is None else float(a["pct"]),
                     "pct": None if r is None else float(r["pct"]), "grade": None if r is None else r["grade"]})
    return render_template("teacher/course.html", c=c, rows=rows, chart_marks=an.chart_course_marks(cid),
                           chart_box=an.chart_course_exam_box(cid), chart_att=an.chart_course_attendance(cid))


@bp.route("/courses/<int:cid>/export.csv")
@guard
def export_course(cid):
    c = own_course(cid)
    m = an.marks_df("WHERE m.course_id=?", (cid,))
    wide = m.pivot_table(index=["roll_no", "student"], columns="exam_type", values="marks").reset_index()
    wide["total"] = wide[[e for e, _ in config.EXAMS if e in wide.columns]].sum(axis=1)
    buf = io.BytesIO(wide.to_csv(index=False).encode())
    return send_file(buf, mimetype="text/csv", as_attachment=True, download_name=f"{c['code']}_marks.csv")


@bp.route("/attendance", methods=["GET", "POST"])
@guard
def attendance():
    courses_ = my_courses()
    cid = request.values.get("course_id", type=int) or (courses_[0]["id"] if courses_ else None)
    d = clean(request.values.get("date")) or date.today().isoformat()
    c = own_course(cid) if cid else None
    studs = course_students(c) if c else []
    if request.method == "POST" and c:
        if d > date.today().isoformat():
            flash("Cannot mark attendance for a future date.", "danger")
        else:
            for s in studs:
                st = request.form.get(f"s{s['user_id']}")
                if st in ("Present", "Absent", "Late"):
                    db.get_db().execute("""INSERT INTO attendance(student_id,course_id,date,status) VALUES (?,?,?,?)
                                           ON CONFLICT(student_id,course_id,date) DO UPDATE SET status=excluded.status""",
                                        (s["user_id"], cid, d, st))
            db.get_db().commit()
            flash(f"Attendance saved for {c['name']} on {d}.", "success")
        return redirect(url_for("teacher.attendance", course_id=cid, date=d))
    existing = {r["student_id"]: r["status"] for r in db.query(
        "SELECT student_id, status FROM attendance WHERE course_id=? AND date=?", (cid, d))} if c else {}
    return render_template("teacher/attendance.html", courses=courses_, c=c, studs=studs, d=d, existing=existing)


@bp.route("/marks", methods=["GET", "POST"])
@guard
def marks():
    courses_ = my_courses()
    cid = request.values.get("course_id", type=int) or (courses_[0]["id"] if courses_ else None)
    exam = request.values.get("exam") or config.EXAMS[0][0]
    mx = dict(config.EXAMS).get(exam)
    if mx is None:
        abort(400)
    c = own_course(cid) if cid else None
    studs = course_students(c) if c else []
    if request.method == "POST" and c:
        bad = 0
        for s in studs:
            raw = clean(request.form.get(f"s{s['user_id']}"))
            if raw == "":
                continue
            try:
                v = float(raw)
                if not 0 <= v <= mx:
                    raise ValueError
            except ValueError:
                bad += 1
                continue
            db.get_db().execute("""INSERT INTO marks(student_id,course_id,exam_type,marks,max_marks) VALUES (?,?,?,?,?)
                                   ON CONFLICT(student_id,course_id,exam_type) DO UPDATE SET marks=excluded.marks""",
                                (s["user_id"], cid, exam, v, mx))
        db.get_db().commit()
        flash(f"Marks saved." + (f" {bad} invalid entr{'y' if bad == 1 else 'ies'} skipped (must be 0-{mx:g})." if bad else ""),
              "warning" if bad else "success")
        return redirect(url_for("teacher.marks", course_id=cid, exam=exam))
    existing = {r["student_id"]: r["marks"] for r in db.query(
        "SELECT student_id, marks FROM marks WHERE course_id=? AND exam_type=?", (cid, exam))} if c else {}
    return render_template("teacher/marks.html", courses=courses_, c=c, studs=studs, exam=exam, mx=mx,
                           exams=config.EXAMS, existing=existing)


@bp.route("/assignments", methods=["GET", "POST"])
@guard
def assignments():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "delete":
            db.execute("DELETE FROM assignments WHERE id=? AND course_id IN (SELECT id FROM courses WHERE teacher_id=?)",
                       (request.form.get("id", type=int), g.user["id"]))
            flash("Assignment deleted.", "info")
        else:
            cid, title, due = request.form.get("course_id", type=int), clean(request.form.get("title")), clean(request.form.get("due_date"))
            own_course(cid)
            if not (title and due):
                flash("Title and due date are required.", "danger")
            else:
                db.execute("INSERT INTO assignments(course_id,title,description,due_date,created_by,created_on) VALUES (?,?,?,?,?,?)",
                           (cid, title, clean(request.form.get("description")), due, g.user["id"], date.today().isoformat()))
                flash("Assignment posted to students.", "success")
        return redirect(url_for("teacher.assignments"))
    rows = db.query("""SELECT a.*, c.name AS course FROM assignments a JOIN courses c ON c.id=a.course_id
                       WHERE c.teacher_id=? ORDER BY a.due_date DESC""", (g.user["id"],))
    return render_template("teacher/assignments.html", rows=rows, courses=my_courses())


@bp.route("/students", methods=["GET", "POST"])
@guard
def students():
    if request.method == "POST":
        sid = request.form.get("student_id", type=int)
        ok = db.query("""SELECT 1 FROM students s JOIN courses c ON c.dept_id=s.dept_id AND c.semester=s.semester
                         WHERE s.user_id=? AND c.teacher_id=?""", (sid, g.user["id"]), one=True)
        text, cat = clean(request.form.get("remark")), request.form.get("category")
        if not ok:
            abort(403)
        if text and cat in ("Positive", "Concern", "General"):
            db.execute("INSERT INTO remarks(student_id,teacher_id,category,remark,created_on) VALUES (?,?,?,?,?)",
                       (sid, g.user["id"], cat, text, date.today().isoformat()))
            flash("Remark added. The student and parent can now see it.", "success")
        else:
            flash("Please write a remark.", "danger")
        return redirect(url_for("teacher.students"))
    studs = db.query("""SELECT DISTINCT s.user_id, s.roll_no, u.full_name, s.semester, d.code AS dept, p.full_name AS parent, p.phone AS parent_phone
                        FROM students s JOIN users u ON u.id=s.user_id JOIN departments d ON d.id=s.dept_id
                        JOIN courses c ON c.dept_id=s.dept_id AND c.semester=s.semester
                        LEFT JOIN users p ON p.id=s.parent_id WHERE c.teacher_id=? ORDER BY s.roll_no""", (g.user["id"],))
    att = an.attendance_pct("WHERE a.course_id IN (SELECT id FROM courses WHERE teacher_id=?)", (g.user["id"],))
    pct = {}
    if not att.empty:
        g_ = att.groupby("student_id")[["present", "total"]].sum()
        pct = (g_["present"] / g_["total"] * 100).round(1).to_dict()
    remarks = db.query("""SELECT r.*, u.full_name AS student FROM remarks r JOIN users u ON u.id=r.student_id
                          WHERE r.teacher_id=? ORDER BY created_on DESC, r.id DESC LIMIT 8""", (g.user["id"],))
    return render_template("teacher/students.html", studs=studs, pct=pct, remarks=remarks)


@bp.route("/timetable")
@guard
def timetable():
    rows = db.query("""SELECT t.*, c.name AS course, c.code, d.code AS dept, c.semester FROM timetable t
                       JOIN courses c ON c.id=t.course_id JOIN departments d ON d.id=c.dept_id
                       WHERE c.teacher_id=?""", (g.user["id"],))
    return render_template("teacher/timetable.html", grid=grid(rows), days=config.DAYS)


@bp.route("/notices", methods=["GET", "POST"])
@guard
def notices():
    if request.method == "POST":
        title, body, aud = clean(request.form.get("title")), clean(request.form.get("body")), request.form.get("audience")
        if title and body and aud in ("student", "parent"):
            db.execute("INSERT INTO notices(title,body,audience,posted_by,posted_on) VALUES (?,?,?,?,?)",
                       (title, body, aud, g.user["id"], date.today().isoformat()))
            flash("Notice published.", "success")
        else:
            flash("Title, message and audience are required.", "danger")
        return redirect(url_for("teacher.notices"))
    rows = db.query("""SELECT n.*, u.full_name AS author FROM notices n LEFT JOIN users u ON u.id=n.posted_by
                       WHERE audience IN ('all','teacher') OR posted_by=? ORDER BY posted_on DESC, n.id DESC""", (g.user["id"],))
    return render_template("shared/notices.html", rows=rows, can_post=True, audiences=["student", "parent"], portal="teacher")
