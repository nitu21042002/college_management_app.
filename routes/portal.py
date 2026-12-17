"""Pages shared by the Student and Parent portals.

Both roles see the same information about ONE student. The only difference is how that
student is resolved: a student sees themself, a parent sees one of their linked children.
`register(bp)` adds the shared routes to the given blueprint.
"""
from flask import abort, flash, g, redirect, render_template, request, session, url_for
from datetime import date

import analytics as an
import config
import db
from utils import clean, login_required


def my_children(parent_id):
    return db.query("""SELECT s.user_id, u.full_name, s.roll_no, s.semester, d.code AS dept
                       FROM students s JOIN users u ON u.id=s.user_id JOIN departments d ON d.id=s.dept_id
                       WHERE s.parent_id=? ORDER BY u.full_name""", (parent_id,))


def current_student_id():
    """Resolve which student's data to show for the logged-in student/parent."""
    if g.user["role"] == "student":
        return g.user["id"]
    kids = my_children(g.user["id"])
    if not kids:
        return None
    wanted = request.args.get("child", type=int) or session.get("child")
    ids = [k["user_id"] for k in kids]
    sid = wanted if wanted in ids else ids[0]
    session["child"] = sid
    return sid


def student_info(sid):
    return db.query("""SELECT s.*, u.full_name, u.email, u.phone, d.name AS dept_name, d.code AS dept_code,
                              p.full_name AS parent_name
                       FROM students s JOIN users u ON u.id=s.user_id JOIN departments d ON d.id=s.dept_id
                       LEFT JOIN users p ON p.id=s.parent_id WHERE s.user_id=?""", (sid,), one=True)


def grid(rows):
    """Group timetable rows by weekday, in order."""
    out = {d: [] for d in config.DAYS}
    for r in rows:
        out.setdefault(r["day"], []).append(r)
    for d in out:
        out[d].sort(key=lambda r: r["start_time"])
    return out


def exam_table(sid):
    """Rows for the report card: per course, marks per exam + total + grade."""
    m = an.marks_df("WHERE m.student_id=?", (sid,))
    res = an.course_results(m)
    rows = []
    for r in res.to_dict("records"):
        per = {e: None for e, _ in config.EXAMS}
        for x in m[m.course_id == r["course_id"]].to_dict("records"):
            per[x["exam_type"]] = x["marks"]
        rows.append({**r, "per_exam": per})
    return rows


def register(bp, role):
    guard = login_required(role)

    def ctx(**extra):
        sid = current_student_id()
        if sid is None:
            return None
        kids = my_children(g.user["id"]) if role == "parent" else []
        return {"sid": sid, "stu": student_info(sid), "kids": kids, "portal": role, **extra}

    def need_ctx(template, **extra):
        c = ctx(**extra)
        if c is None:
            return render_template("portal/no_child.html", portal=role)
        return render_template(template, **c)

    @bp.route("/dashboard")
    @guard
    def dashboard():
        sid = current_student_id()
        if sid is None:
            return render_template("portal/no_child.html", portal=role)
        notices = db.query("SELECT * FROM notices WHERE audience IN ('all',?) ORDER BY posted_on DESC, id DESC LIMIT 4", (role,))
        remarks = db.query("""SELECT r.*, u.full_name AS teacher FROM remarks r LEFT JOIN users u ON u.id=r.teacher_id
                              WHERE student_id=? ORDER BY created_on DESC, id DESC LIMIT 3""", (sid,))
        due = db.query("""SELECT a.*, c.name AS course FROM assignments a JOIN courses c ON c.id=a.course_id
                          JOIN students s ON s.dept_id=c.dept_id AND s.semester=c.semester
                          WHERE s.user_id=? AND a.due_date>=? ORDER BY a.due_date LIMIT 4""", (sid, date.today().isoformat()))
        return render_template("portal/dashboard.html", **ctx(
            summary=an.student_summary(sid), notices=notices, remarks=remarks, due=due,
            chart_att=an.chart_student_attendance(sid), chart_marks=an.chart_student_marks(sid)))

    @bp.route("/attendance")
    @guard
    def attendance():
        sid = current_student_id()
        if sid is None:
            return render_template("portal/no_child.html", portal=role)
        recent = db.query("""SELECT a.date, a.status, c.name AS course FROM attendance a JOIN courses c ON c.id=a.course_id
                             WHERE a.student_id=? ORDER BY a.date DESC, c.name LIMIT 40""", (sid,))
        return render_template("portal/attendance.html", **ctx(
            summary=an.student_summary(sid), recent=recent,
            chart_att=an.chart_student_attendance(sid), chart_trend=an.chart_student_trend(sid)))

    @bp.route("/results")
    @guard
    def marks():
        sid = current_student_id()
        if sid is None:
            return render_template("portal/no_child.html", portal=role)
        return render_template("portal/marks.html", **ctx(
            rows=exam_table(sid), summary=an.student_summary(sid), exams=config.EXAMS,
            chart_marks=an.chart_student_marks(sid)))

    @bp.route("/report-card")
    @guard
    def report_card():
        sid = current_student_id()
        if sid is None:
            return render_template("portal/no_child.html", portal=role)
        return render_template("portal/report_card.html", **ctx(
            rows=exam_table(sid), summary=an.student_summary(sid), exams=config.EXAMS,
            remarks=db.query("SELECT r.*, u.full_name AS teacher FROM remarks r LEFT JOIN users u ON u.id=r.teacher_id "
                             "WHERE student_id=? ORDER BY created_on DESC", (sid,))))

    @bp.route("/fees", methods=["GET", "POST"])
    @guard
    def fees():
        sid = current_student_id()
        if sid is None:
            return render_template("portal/no_child.html", portal=role)
        if request.method == "POST":
            # Demo "pay now": parents/students can settle a fee (no real gateway)
            fee = db.query("SELECT * FROM fees WHERE id=? AND student_id=?", (request.form.get("fee_id", type=int), sid), one=True)
            try:
                amt = float(request.form.get("amount", 0))
            except ValueError:
                amt = 0
            if not fee or amt <= 0 or amt > fee["amount"] - fee["paid"] + 1e-9:
                flash("Enter a valid amount no greater than the balance.", "danger")
            else:
                db.execute("UPDATE fees SET paid=paid+?, last_paid_on=? WHERE id=?", (amt, date.today().isoformat(), fee["id"]))
                flash(f"Payment of ₹{amt:,.0f} recorded (demo payment).", "success")
            return redirect(url_for(f"{role}.fees"))
        rows = db.query("SELECT * FROM fees WHERE student_id=? ORDER BY due_date", (sid,))
        return render_template("portal/fees.html", **ctx(rows=rows, summary=an.student_summary(sid)))

    @bp.route("/timetable")
    @guard
    def timetable():
        sid = current_student_id()
        if sid is None:
            return render_template("portal/no_child.html", portal=role)
        s = student_info(sid)
        rows = db.query("""SELECT t.*, c.name AS course, c.code, u.full_name AS teacher FROM timetable t
                           JOIN courses c ON c.id=t.course_id LEFT JOIN users u ON u.id=c.teacher_id
                           WHERE c.dept_id=? AND c.semester=?""", (s["dept_id"], s["semester"]))
        return render_template("portal/timetable.html", **ctx(grid=grid(rows), days=config.DAYS))

    @bp.route("/assignments")
    @guard
    def assignments():
        sid = current_student_id()
        if sid is None:
            return render_template("portal/no_child.html", portal=role)
        s = student_info(sid)
        rows = db.query("""SELECT a.*, c.name AS course, u.full_name AS teacher FROM assignments a
                           JOIN courses c ON c.id=a.course_id LEFT JOIN users u ON u.id=a.created_by
                           WHERE c.dept_id=? AND c.semester=? ORDER BY a.due_date DESC""", (s["dept_id"], s["semester"]))
        return render_template("portal/assignments.html", **ctx(rows=rows))

    @bp.route("/remarks")
    @guard
    def remarks():
        sid = current_student_id()
        if sid is None:
            return render_template("portal/no_child.html", portal=role)
        rows = db.query("SELECT r.*, u.full_name AS teacher FROM remarks r LEFT JOIN users u ON u.id=r.teacher_id "
                        "WHERE student_id=? ORDER BY created_on DESC, id DESC", (sid,))
        return render_template("portal/remarks.html", **ctx(rows=rows))

    @bp.route("/leaves", methods=["GET", "POST"])
    @guard
    def leaves():
        sid = current_student_id()
        if sid is None:
            return render_template("portal/no_child.html", portal=role)
        if request.method == "POST":
            f, t, why = clean(request.form.get("from_date")), clean(request.form.get("to_date")), clean(request.form.get("reason"))
            if not (f and t and why) or t < f:
                flash("Please give valid dates (to-date not before from-date) and a reason.", "danger")
            else:
                db.execute("INSERT INTO leave_requests(student_id,from_date,to_date,reason,applied_on) VALUES (?,?,?,?,?)",
                           (sid, f, t, why, date.today().isoformat()))
                flash("Leave request submitted for approval.", "success")
            return redirect(url_for(f"{role}.leaves"))
        rows = db.query("SELECT * FROM leave_requests WHERE student_id=? ORDER BY applied_on DESC, id DESC", (sid,))
        return render_template("portal/leaves.html", **ctx(rows=rows))

    @bp.route("/notices")
    @guard
    def notices():
        rows = db.query("""SELECT n.*, u.full_name AS author FROM notices n LEFT JOIN users u ON u.id=n.posted_by
                           WHERE audience IN ('all',?) ORDER BY posted_on DESC, id DESC""", (role,))
        return render_template("shared/notices.html", rows=rows, can_post=False, portal=role, **{"kids": ctx_kids(role), "stu": None})

    def ctx_kids(r):
        return my_children(g.user["id"]) if r == "parent" else []
