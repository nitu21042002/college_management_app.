"""Login / logout / profile for all four roles."""
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import db
from utils import clean, home_for, login_required

bp = Blueprint("auth", __name__)

ROLES = ["student", "teacher", "parent", "admin"]


@bp.route("/")
def index():
    if g.user:
        return redirect(home_for(g.user["role"]))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(home_for(g.user["role"]))
    chosen = request.values.get("role", "student")
    if chosen not in ROLES:
        chosen = "student"
    if request.method == "POST":
        username, password = clean(request.form.get("username")), request.form.get("password", "")
        user = db.query("SELECT * FROM users WHERE username=? AND role=? AND active=1", (username, chosen), one=True)
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"], session["role"] = user["id"], user["role"]
            flash(f"Welcome back, {user['full_name']}!", "success")
            return redirect(home_for(user["role"]))
        flash("Invalid username or password for the selected role.", "danger")
    return render_template("login.html", roles=ROLES, chosen=chosen)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required()
def profile():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "contact":
            db.execute("UPDATE users SET email=?, phone=? WHERE id=?",
                       (clean(request.form.get("email")), clean(request.form.get("phone")), g.user["id"]))
            flash("Contact details updated.", "success")
        elif action == "password":
            row = db.query("SELECT password_hash FROM users WHERE id=?", (g.user["id"],), one=True)
            new = request.form.get("new_password", "")
            if not check_password_hash(row["password_hash"], request.form.get("old_password", "")):
                flash("Current password is incorrect.", "danger")
            elif len(new) < 6 or new != request.form.get("confirm_password"):
                flash("New password must be at least 6 characters and match the confirmation.", "danger")
            else:
                db.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new), g.user["id"]))
                flash("Password changed.", "success")
        return redirect(url_for("auth.profile"))
    return render_template("shared/profile.html")
