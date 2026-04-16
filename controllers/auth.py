import re

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from extensions import db
from models.user import User

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

_EMAIL_RE = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return _role_redirect()

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        errors = _validate_registration(username, email, password, confirm)
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("auth/register.html", username=username, email=email)

        user = User(username=username, email=email, role="user")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        flash("Account created successfully. Please sign in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return _role_redirect()

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))

        user = User.query.filter_by(email=email).first()

        if not user or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", email=email)

        if not user.is_active:
            flash("Your account has been deactivated. Contact an administrator.", "danger")
            return render_template("auth/login.html", email=email)

        login_user(user, remember=remember)

        next_page = request.args.get("next")
        if next_page:
            return redirect(next_page)
        return _role_redirect()

    return render_template("auth/login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))


# ── Helpers ────────────────────────────────────────────────────────────────────


def _role_redirect():
    if current_user.is_admin():
        return redirect(url_for("admin.dashboard"))
    return redirect(url_for("user.dashboard"))


def _validate_registration(username, email, password, confirm):
    errors = []
    if not username or len(username) < 3:
        errors.append("Username must be at least 3 characters.")
    if len(username) > 80:
        errors.append("Username must be 80 characters or fewer.")
    if not _EMAIL_RE.match(email):
        errors.append("Please enter a valid email address.")
    if len(password) < 8:
        errors.append("Password must be at least 8 characters.")
    if password != confirm:
        errors.append("Passwords do not match.")
    if User.query.filter_by(email=email).first():
        errors.append("An account with this email already exists.")
    if User.query.filter_by(username=username).first():
        errors.append("That username is already taken.")
    return errors
