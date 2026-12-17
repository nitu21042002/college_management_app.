"""Auth decorators, CSRF protection and grading helpers."""
import secrets
from functools import wraps

from flask import abort, flash, redirect, request, session, url_for

import config


# ---------- grading ----------
def grade_for(pct):
    """Return (letter, grade_point) for a percentage."""
    for cutoff, letter, gp in [(90, "O", 10), (80, "A+", 9), (70, "A", 8),
                               (60, "B", 7), (50, "C", 6), (40, "P", 5)]:
        if pct >= cutoff:
            return letter, gp
    return "F", 0


# ---------- auth ----------
def login_required(*roles):
    """@login_required('admin') or @login_required('student','parent')."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if "user_id" not in session:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("auth.login"))
            if roles and session.get("role") not in roles:
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco


def home_for(role):
    return url_for(f"{role}.dashboard")


# ---------- CSRF ----------
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def csrf_protect():
    if request.method == "POST":
        sent = request.form.get("_csrf", "")
        if not sent or not secrets.compare_digest(sent, session.get("_csrf", "")):
            abort(400, "Invalid or missing CSRF token. Reload the page and try again.")


def clean(value, default=""):
    return (value or default).strip()
