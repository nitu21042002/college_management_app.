"""College Management System - Flask entry point.

Run:  python app.py      then open  http://127.0.0.1:5000
"""
import os
from datetime import date

from flask import Flask, g, render_template, request, session

import config
import db
from utils import csrf_protect, csrf_token

# Sidebar navigation per role: (endpoint, label)
NAV = {
    "admin": [("dashboard", "Dashboard"), ("students", "Students"), ("teachers", "Teachers"), ("parents", "Parents"),
              ("courses", "Courses"), ("timetable", "Timetable"), ("fees", "Fees"), ("leaves", "Leave requests"),
              ("notices", "Notices"), ("reports", "Reports & analytics")],
    "teacher": [("dashboard", "Dashboard"), ("courses", "My courses"), ("attendance", "Mark attendance"),
                ("marks", "Enter marks"), ("assignments", "Assignments"), ("students", "Students & remarks"),
                ("timetable", "Timetable"), ("notices", "Notices")],
    "student": [("dashboard", "Dashboard"), ("attendance", "Attendance"), ("marks", "Results"), ("fees", "Fees"),
                ("timetable", "Timetable"), ("assignments", "Assignments"), ("remarks", "Teacher remarks"),
                ("leaves", "Leave"), ("report_card", "Report card"), ("notices", "Notices")],
    "parent": [("dashboard", "Dashboard"), ("attendance", "Attendance"), ("marks", "Results"), ("fees", "Fees"),
               ("timetable", "Timetable"), ("assignments", "Assignments"), ("remarks", "Teacher remarks"),
               ("leaves", "Leave"), ("report_card", "Report card"), ("notices", "Notices")],
}


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.get_secret_key()
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.teardown_appcontext(db.close_db)

    if not os.path.exists(config.DB_PATH):
        import seed
        seed.seed()
        print("First run: demo database created and seeded.")

    from routes import admin, auth, parent, student, teacher
    for module in (auth, admin, teacher, student, parent):
        app.register_blueprint(module.bp)

    @app.before_request
    def load_user():
        g.user = None
        if "user_id" in session:
            g.user = db.query("SELECT id, username, role, full_name, email, phone FROM users WHERE id=? AND active=1",
                              (session["user_id"],), one=True)
            if g.user is None:
                session.clear()
        if request.endpoint != "static":
            csrf_protect()

    @app.context_processor
    def inject():
        role = g.user["role"] if g.user else None
        return {"csrf_token": csrf_token, "college_name": config.COLLEGE_NAME, "nav": NAV.get(role, []),
                "role": role, "today": date.today().isoformat(), "min_att": config.MIN_ATTENDANCE,
                "inr": lambda v: f"₹{v:,.0f}"}

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("shared/error.html", code=403, msg="You do not have access to this page."), 403

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("shared/error.html", code=404, msg="Page not found."), 404

    @app.errorhandler(400)
    def bad(e):
        return render_template("shared/error.html", code=400, msg=getattr(e, "description", "Bad request")), 400

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=5000)
