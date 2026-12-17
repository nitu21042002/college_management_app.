"""Administrator dashboard: full management of students, teachers, parents, courses, fees, etc."""
import io
import sqlite3
from datetime import date

import pandas as pd
from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   send_file, url_for)
from werkzeug.security import generate_password_hash

import analytics as an
import config
import db
from routes.portal import exam_table, grid, student_info
from utils import clean, login_required

bp = Blueprint("admin", __name__, url_prefix="/admin")
guard = login_required("admin")


def depts():
    return db.query("SELECT * FROM departments ORDER BY code")


def teachers_list():
    return db.query("SELECT u.id, u.full_name FROM users u WHERE role='teacher' AND active=1 ORDER BY full_name")


def csv_response(frame, name):
    return send_file(io.BytesIO(frame.to_csv(index=False).encode()), mimetype="text/csv",
                     as_attachment=True, download_name=name)


def save_user(role, uid=None, username=None, default_pw=None):
    """Insert or update a users row from the posted form. Returns the user id."""
    name, email, phone = clean(request.form.get("full_name")), clean(request.form.get("email")), clean(request.form.get("phone"))
    if not name:
        raise ValueError("Full name is required.")
    if uid is None:
        username = clean(request.form.get("username")).lower()
        if not username:
            raise ValueError("Username is required.")
        pw = request.form.get("password") or default_pw
        if len(pw) < 6:
            raise ValueError("Password must be at least 6 characters.")
        return db.execute("INSERT INTO users(username,password_hash,role,full_name,email,phone) VALUES (?,?,?,?,?,?)",
                          (username, generate_password_hash(pw), role, name, email, phone))
    db.execute("UPDATE users SET full_name=?, email=?, phone=?, active=? WHERE id=?",
               (name, email, phone, 1 if request.form.get("active", "1") == "1" else 0, uid))
    return uid


# ------------------------------------------------------------------ dashboard
@bp.route("/dashboard")
@guard
def dashboard():
    one = lambda sql, *a: db.query(sql, a, one=True)[0]
    stats = {
        "students": one("SELECT COUNT(*) FROM students"), "teachers": one("SELECT COUNT(*) FROM teachers"),
        "parents": one("SELECT COUNT(*) FROM parents"), "courses": one("SELECT COUNT(*) FROM courses"),
        "pending_leaves": one("SELECT COUNT(*) FROM leave_requests WHERE status='Pending'"),
        "collected": one("SELECT COALESCE(SUM(paid),0) FROM fees"), "pending": one("SELECT COALESCE(SUM(amount-paid),0) FROM fees"),
    }
    a = an.attendance_pct().groupby("student_id")[["present", "total"]].sum()
    stats["avg_att"] = round(float((a["present"] / a["total"]).mean() * 100), 1) if not a.empty else 0
    stats["low_att"] = int((a["present"] / a["total"] * 100 < config.MIN_ATTENDANCE).sum()) if not a.empty else 0
    notices = db.query("SELECT * FROM notices ORDER BY posted_on DESC, id DESC LIMIT 4")
    return render_template("admin/dashboard.html", s=stats, notices=notices,
                           chart_dept=an.chart_dept_students(), chart_fees=an.chart_fees(), chart_grades=an.chart_grade_dist(),
                           chart_scatter=an.chart_att_vs_marks())


# ------------------------------------------------------------------ students
@bp.route("/students")
@guard
def students():
    q, dept, sem = clean(request.args.get("q")), request.args.get("dept", type=int), request.args.get("sem", type=int)
    sql = """SELECT s.user_id, s.roll_no, u.full_name, u.active, s.semester, d.code AS dept, p.full_name AS parent
             FROM students s JOIN users u ON u.id=s.user_id JOIN departments d ON d.id=s.dept_id
             LEFT JOIN users p ON p.id=s.parent_id WHERE 1=1"""
    args = []
    if q:
        sql += " AND (u.full_name LIKE ? OR s.roll_no LIKE ?)"
        args += [f"%{q}%"] * 2
    if dept:
        sql += " AND s.dept_id=?"
        args.append(dept)
    if sem:
        sql += " AND s.semester=?"
        args.append(sem)
    return render_template("admin/students.html", rows=db.query(sql + " ORDER BY s.roll_no", args), depts=depts(),
                           q=q, dept=dept, sem=sem)


@bp.route("/students/new", methods=["GET", "POST"])
@bp.route("/students/<int:sid>/edit", methods=["GET", "POST"])
@guard
def student_form(sid=None):
    row = student_info(sid) if sid else None
    if sid and not row:
        abort(404)
    if request.method == "POST":
        try:
            uid = save_user("student", sid, default_pw="student123")
            vals = (clean(request.form.get("roll_no")).upper(), request.form.get("dept_id", type=int),
                    request.form.get("semester", type=int), request.form.get("parent_id", type=int) or None,
                    request.form.get("admission_year", type=int), clean(request.form.get("dob")),
                    request.form.get("gender"), clean(request.form.get("address")))
            if not vals[0] or not vals[1] or not vals[2]:
                raise ValueError("Roll number, department and semester are required.")
            if sid:
                db.execute("""UPDATE students SET roll_no=?, dept_id=?, semester=?, parent_id=?, admission_year=?, dob=?,
                              gender=?, address=? WHERE user_id=?""", vals + (sid,))
            else:
                db.execute("INSERT INTO students(user_id,roll_no,dept_id,semester,parent_id,admission_year,dob,gender,address) "
                           "VALUES (?,?,?,?,?,?,?,?,?)", (uid,) + vals)
            flash("Student saved." + ("" if sid else " Default password: student123 (unless you set one)."), "success")
            return redirect(url_for("admin.students"))
        except (ValueError, sqlite3.IntegrityError) as e:
            if not sid:  # roll-number clash after the user row was created: roll the user back
                db.execute("DELETE FROM users WHERE username=? AND role='student' AND id NOT IN (SELECT user_id FROM students)",
                           (clean(request.form.get("username")).lower(),))
            flash(str(e) if isinstance(e, ValueError) else "Username or roll number already exists.", "danger")
            row = request.form
    parents = db.query("SELECT id, full_name, username FROM users WHERE role='parent' ORDER BY full_name")
    return render_template("admin/student_form.html", r=row, depts=depts(), parents=parents, sid=sid)


@bp.route("/students/<int:sid>")
@guard
def student_view(sid):
    s = student_info(sid)
    if not s:
        abort(404)
    return render_template("admin/student_view.html", s=s, summary=an.student_summary(sid), rows=exam_table(sid), exams=config.EXAMS,
                           chart_att=an.chart_student_attendance(sid), chart_marks=an.chart_student_marks(sid))


@bp.route("/users/<int:uid>/delete", methods=["POST"])
@guard
def user_delete(uid):
    u = db.query("SELECT role FROM users WHERE id=?", (uid,), one=True)
    if not u or u["role"] == "admin":
        abort(400, "Cannot delete this user.")
    db.execute("DELETE FROM users WHERE id=?", (uid,))
    flash("User and all related records deleted.", "info")
    return redirect(url_for({"student": "admin.students", "teacher": "admin.teachers", "parent": "admin.parents"}[u["role"]]))


@bp.route("/users/<int:uid>/reset-password", methods=["POST"])
@guard
def reset_password(uid):
    pw = request.form.get("password", "")
    if len(pw) < 6:
        flash("Password must be at least 6 characters.", "danger")
    else:
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(pw), uid))
        flash("Password reset.", "success")
    return redirect(request.referrer or url_for("admin.dashboard"))


# ------------------------------------------------------------------ teachers
@bp.route("/teachers")
@guard
def teachers():
    rows = db.query("""SELECT u.id, u.full_name, u.username, u.email, u.phone, u.active, t.designation, d.code AS dept,
                              (SELECT COUNT(*) FROM courses c WHERE c.teacher_id=u.id) AS n_courses
                       FROM teachers t JOIN users u ON u.id=t.user_id JOIN departments d ON d.id=t.dept_id ORDER BY d.code, u.full_name""")
    return render_template("admin/teachers.html", rows=rows)


@bp.route("/teachers/new", methods=["GET", "POST"])
@bp.route("/teachers/<int:tid>/edit", methods=["GET", "POST"])
@guard
def teacher_form(tid=None):
    row = db.query("""SELECT u.*, t.dept_id, t.designation, t.qualification FROM users u JOIN teachers t ON t.user_id=u.id
                      WHERE u.id=?""", (tid,), one=True) if tid else None
    if tid and not row:
        abort(404)
    if request.method == "POST":
        try:
            uid = save_user("teacher", tid, default_pw="teacher123")
            vals = (request.form.get("dept_id", type=int), clean(request.form.get("designation")), clean(request.form.get("qualification")))
            if tid:
                db.execute("UPDATE teachers SET dept_id=?, designation=?, qualification=? WHERE user_id=?", vals + (tid,))
            else:
                db.execute("INSERT INTO teachers VALUES (?,?,?,?)", (uid,) + vals)
            flash("Teacher saved." + ("" if tid else " Default password: teacher123 (unless you set one)."), "success")
            return redirect(url_for("admin.teachers"))
        except (ValueError, sqlite3.IntegrityError) as e:
            flash(str(e) if isinstance(e, ValueError) else "That username already exists.", "danger")
            row = request.form
    return render_template("admin/teacher_form.html", r=row, depts=depts(), tid=tid)


# ------------------------------------------------------------------ parents
@bp.route("/parents")
@guard
def parents():
    rows = db.query("""SELECT u.id, u.full_name, u.username, u.email, u.phone, u.active, p.occupation,
                              (SELECT GROUP_CONCAT(su.full_name, ', ') FROM students s JOIN users su ON su.id=s.user_id
                               WHERE s.parent_id=u.id) AS children
                       FROM parents p JOIN users u ON u.id=p.user_id ORDER BY u.full_name""")
    return render_template("admin/parents.html", rows=rows)


@bp.route("/parents/new", methods=["GET", "POST"])
@bp.route("/parents/<int:pid>/edit", methods=["GET", "POST"])
@guard
def parent_form(pid=None):
    row = db.query("SELECT u.*, p.occupation, p.address FROM users u JOIN parents p ON p.user_id=u.id WHERE u.id=?", (pid,), one=True) if pid else None
    if pid and not row:
        abort(404)
    if request.method == "POST":
        try:
            uid = save_user("parent", pid, default_pw="parent123")
            vals = (clean(request.form.get("occupation")), clean(request.form.get("address")))
            if pid:
                db.execute("UPDATE parents SET occupation=?, address=? WHERE user_id=?", vals + (pid,))
            else:
                db.execute("INSERT INTO parents VALUES (?,?,?)", (uid,) + vals)
            flash("Parent saved. Link children from the student's edit page." + ("" if pid else " Default password: parent123."), "success")
            return redirect(url_for("admin.parents"))
        except (ValueError, sqlite3.IntegrityError) as e:
            flash(str(e) if isinstance(e, ValueError) else "That username already exists.", "danger")
            row = request.form
    return render_template("admin/parent_form.html", r=row, pid=pid)


# ------------------------------------------------------------------ courses
@bp.route("/courses", methods=["GET", "POST"])
@guard
def courses():
    if request.method == "POST":
        try:
            db.execute("INSERT INTO courses(code,name,dept_id,semester,credits,teacher_id) VALUES (?,?,?,?,?,?)",
                       (clean(request.form.get("code")).upper(), clean(request.form.get("name")), request.form.get("dept_id", type=int),
                        request.form.get("semester", type=int), request.form.get("credits", type=int) or 3,
                        request.form.get("teacher_id", type=int) or None))
            flash("Course added.", "success")
        except sqlite3.IntegrityError:
            flash("Course code already exists or a field is missing.", "danger")
        return redirect(url_for("admin.courses"))
    rows = db.query("""SELECT c.*, d.code AS dept, u.full_name AS teacher,
                              (SELECT COUNT(*) FROM students s WHERE s.dept_id=c.dept_id AND s.semester=c.semester) AS n_students
                       FROM courses c JOIN departments d ON d.id=c.dept_id LEFT JOIN users u ON u.id=c.teacher_id
                       ORDER BY d.code, c.semester, c.code""")
    return render_template("admin/courses.html", rows=rows, depts=depts(), teachers=teachers_list())


@bp.route("/courses/<int:cid>/assign", methods=["POST"])
@guard
def course_assign(cid):
    db.execute("UPDATE courses SET teacher_id=? WHERE id=?", (request.form.get("teacher_id", type=int) or None, cid))
    flash("Teacher assignment updated.", "success")
    return redirect(url_for("admin.courses"))


@bp.route("/courses/<int:cid>/delete", methods=["POST"])
@guard
def course_delete(cid):
    db.execute("DELETE FROM courses WHERE id=?", (cid,))
    flash("Course deleted (with its attendance, marks and timetable entries).", "info")
    return redirect(url_for("admin.courses"))


# ------------------------------------------------------------------ timetable
@bp.route("/timetable", methods=["GET", "POST"])
@guard
def timetable():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "delete":
            db.execute("DELETE FROM timetable WHERE id=?", (request.form.get("id", type=int),))
            flash("Slot removed.", "info")
        else:
            st, en = clean(request.form.get("start_time")), clean(request.form.get("end_time"))
            if request.form.get("day") in config.DAYS and st and en and st < en:
                db.execute("INSERT INTO timetable(course_id,day,start_time,end_time,room) VALUES (?,?,?,?,?)",
                           (request.form.get("course_id", type=int), request.form.get("day"), st, en, clean(request.form.get("room"))))
                flash("Slot added.", "success")
            else:
                flash("Choose a day and a valid time range.", "danger")
        return redirect(url_for("admin.timetable", dept=request.form.get("dept"), sem=request.form.get("sem")))
    dept, sem = request.args.get("dept", type=int) or depts()[0]["id"], request.args.get("sem", type=int) or 1
    rows = db.query("""SELECT t.*, c.name AS course, c.code, u.full_name AS teacher FROM timetable t
                       JOIN courses c ON c.id=t.course_id LEFT JOIN users u ON u.id=c.teacher_id
                       WHERE c.dept_id=? AND c.semester=?""", (dept, sem))
    cs = db.query("SELECT id, code, name FROM courses WHERE dept_id=? AND semester=? ORDER BY code", (dept, sem))
    return render_template("admin/timetable.html", grid=grid(rows), days=config.DAYS, depts=depts(), dept=dept, sem=sem, cs=cs)


# ------------------------------------------------------------------ fees
@bp.route("/fees", methods=["GET", "POST"])
@guard
def fees():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "pay":
            fee = db.query("SELECT * FROM fees WHERE id=?", (request.form.get("fee_id", type=int),), one=True)
            try:
                amt = float(request.form.get("amount", 0))
            except ValueError:
                amt = 0
            if fee and 0 < amt <= fee["amount"] - fee["paid"] + 1e-9:
                db.execute("UPDATE fees SET paid=paid+?, last_paid_on=? WHERE id=?", (amt, date.today().isoformat(), fee["id"]))
                flash(f"Recorded payment of ₹{amt:,.0f}.", "success")
            else:
                flash("Invalid payment amount.", "danger")
        elif action == "add":
            try:
                amt = float(request.form.get("amount", 0))
                assert amt > 0
                db.execute("INSERT INTO fees(student_id,description,amount,due_date) VALUES (?,?,?,?)",
                           (request.form.get("student_id", type=int), clean(request.form.get("description")), amt, clean(request.form.get("due_date"))))
                flash("Fee added.", "success")
            except (ValueError, AssertionError, sqlite3.IntegrityError):
                flash("Select a student and enter a valid description, amount and due date.", "danger")
        return redirect(url_for("admin.fees", status=request.args.get("status")))
    status = request.args.get("status", "all")
    sql = """SELECT f.*, u.full_name, s.roll_no, d.code AS dept FROM fees f JOIN students s ON s.user_id=f.student_id
             JOIN users u ON u.id=s.user_id JOIN departments d ON d.id=s.dept_id"""
    if status == "pending":
        sql += " WHERE f.paid < f.amount"
    elif status == "paid":
        sql += " WHERE f.paid >= f.amount"
    rows = db.query(sql + " ORDER BY f.due_date, s.roll_no")
    studs = db.query("SELECT s.user_id, s.roll_no, u.full_name FROM students s JOIN users u ON u.id=s.user_id ORDER BY s.roll_no")
    return render_template("admin/fees.html", rows=rows, status=status, studs=studs)


# ------------------------------------------------------------------ leaves
@bp.route("/leaves", methods=["GET", "POST"])
@guard
def leaves():
    if request.method == "POST":
        decision = request.form.get("decision")
        if decision in ("Approved", "Rejected"):
            db.execute("UPDATE leave_requests SET status=?, decided_by=? WHERE id=?",
                       (decision, g.user["id"], request.form.get("id", type=int)))
            flash(f"Leave {decision.lower()}.", "success")
        return redirect(url_for("admin.leaves"))
    rows = db.query("""SELECT l.*, u.full_name, s.roll_no FROM leave_requests l JOIN students s ON s.user_id=l.student_id
                       JOIN users u ON u.id=s.user_id ORDER BY (l.status='Pending') DESC, l.applied_on DESC, l.id DESC""")
    return render_template("admin/leaves.html", rows=rows)


# ------------------------------------------------------------------ notices
@bp.route("/notices", methods=["GET", "POST"])
@guard
def notices():
    if request.method == "POST":
        if request.form.get("action") == "delete":
            db.execute("DELETE FROM notices WHERE id=?", (request.form.get("id", type=int),))
            flash("Notice deleted.", "info")
        else:
            title, body, aud = clean(request.form.get("title")), clean(request.form.get("body")), request.form.get("audience")
            if title and body and aud in ("all", "student", "teacher", "parent"):
                db.execute("INSERT INTO notices(title,body,audience,posted_by,posted_on) VALUES (?,?,?,?,?)",
                           (title, body, aud, g.user["id"], date.today().isoformat()))
                flash("Notice published.", "success")
            else:
                flash("Title, message and audience are required.", "danger")
        return redirect(url_for("admin.notices"))
    rows = db.query("SELECT n.*, u.full_name AS author FROM notices n LEFT JOIN users u ON u.id=n.posted_by ORDER BY posted_on DESC, n.id DESC")
    return render_template("shared/notices.html", rows=rows, can_post=True, can_delete=True,
                           audiences=["all", "student", "teacher", "parent"], portal="admin")


# ------------------------------------------------------------------ reports
@bp.route("/reports")
@guard
def reports():
    frame = an.student_report_frame()
    top = frame.sort_values("sgpa", ascending=False).head(5).to_dict("records")
    risk = frame[(frame["attendance_pct"] < config.MIN_ATTENDANCE) | (frame["avg_score_pct"] < 40)].to_dict("records")
    return render_template("admin/reports.html", top=top, risk=risk, chart_heat=an.chart_dept_heatmap(),
                           chart_scatter=an.chart_att_vs_marks(), chart_grades=an.chart_grade_dist(), chart_dept=an.chart_dept_students())


@bp.route("/reports/students.csv")
@guard
def export_students():
    return csv_response(an.student_report_frame(), "student_summary.csv")


@bp.route("/reports/attendance.csv")
@guard
def export_attendance():
    a = an.attendance_pct()
    names = db.df("SELECT s.user_id AS student_id, s.roll_no, u.full_name AS student FROM students s JOIN users u ON u.id=s.user_id")
    out = a.merge(names, on="student_id")[["roll_no", "student", "code", "course", "present", "total", "pct"]]
    return csv_response(out.rename(columns={"pct": "attendance_pct"}).sort_values(["roll_no", "code"]), "attendance_by_course.csv")


@bp.route("/reports/results.csv")
@guard
def export_results():
    r = an.course_results(an.marks_df())
    names = db.df("SELECT s.user_id AS student_id, s.roll_no, u.full_name AS student FROM students s JOIN users u ON u.id=s.user_id")
    out = r.merge(names, on="student_id")[["roll_no", "student", "course", "credits", "marks", "max_marks", "pct", "grade", "gp"]]
    return csv_response(out.sort_values(["roll_no", "course"]), "results.csv")
