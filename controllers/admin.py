from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from extensions import db
from models.uploaded_file import UploadedFile
from models.user import User

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


# ── RBAC decorator ─────────────────────────────────────────────────────────────


def admin_required(f):
    """
    Route decorator that returns 403 for any non-admin caller.
    Applied in addition to @login_required so both auth and role are checked.
    """

    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            abort(403)
        return f(*args, **kwargs)

    return decorated


# ── Dashboard ──────────────────────────────────────────────────────────────────


@admin_bp.route("/dashboard")
@login_required
@admin_required
def dashboard():
    total_users = User.query.filter_by(role="user").count()
    total_files = UploadedFile.query.filter_by(is_deleted=False).count()
    total_admins = User.query.filter_by(role="admin").count()

    recent_files = (
        UploadedFile.query.filter_by(is_deleted=False)
        .order_by(UploadedFile.uploaded_at.desc())
        .limit(10)
        .all()
    )
    recent_users = User.query.order_by(User.created_at.desc()).limit(5).all()

    return render_template(
        "admin/dashboard.html",
        total_users=total_users,
        total_files=total_files,
        total_admins=total_admins,
        recent_files=recent_files,
        recent_users=recent_users,
    )


# ── User management ────────────────────────────────────────────────────────────


@admin_bp.route("/users")
@login_required
@admin_required
def users():
    page = request.args.get("page", 1, type=int)
    search = request.args.get("search", "").strip()

    q = User.query
    if search:
        q = q.filter(
            User.email.ilike(f"%{search}%") | User.username.ilike(f"%{search}%")
        )

    pagination = q.order_by(User.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    return render_template("admin/users.html", users=pagination, search=search)


@admin_bp.route("/user/<int:user_id>")
@login_required
@admin_required
def user_detail(user_id):
    user = User.query.get_or_404(user_id)
    page = request.args.get("page", 1, type=int)

    files = (
        UploadedFile.query.filter_by(user_id=user_id, is_deleted=False)
        .order_by(UploadedFile.uploaded_at.desc())
        .paginate(page=page, per_page=20, error_out=False)
    )
    return render_template("admin/user_detail.html", user=user, files=files)


@admin_bp.route("/user/<int:user_id>/toggle_active", methods=["POST"])
@login_required
@admin_required
def toggle_user_active(user_id):
    user = User.query.get_or_404(user_id)

    if user.role == "admin":
        flash("Cannot deactivate admin accounts.", "danger")
        return redirect(url_for("admin.users"))

    user.is_active = not user.is_active
    db.session.commit()

    status = "activated" if user.is_active else "deactivated"
    flash(f"User {user.email} has been {status}.", "success")
    return redirect(url_for("admin.user_detail", user_id=user_id))


# ── File management ────────────────────────────────────────────────────────────


@admin_bp.route("/files")
@login_required
@admin_required
def files():
    page = request.args.get("page", 1, type=int)
    search = request.args.get("search", "").strip()
    type_filter = request.args.get("type", "")
    user_id_filter = request.args.get("user_id", 0, type=int)

    q = (
        UploadedFile.query.join(User, UploadedFile.user_id == User.id)
        .filter(UploadedFile.is_deleted == False)
    )

    if search:
        q = q.filter(
            UploadedFile.original_filename.ilike(f"%{search}%")
            | User.email.ilike(f"%{search}%")
            | User.username.ilike(f"%{search}%")
        )

    if type_filter in ("pdf", "image"):
        q = q.filter(UploadedFile.file_type == type_filter)

    if user_id_filter:
        q = q.filter(UploadedFile.user_id == user_id_filter)

    pagination = q.order_by(UploadedFile.uploaded_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    users_list = User.query.order_by(User.username).all()

    return render_template(
        "admin/files.html",
        files=pagination,
        search=search,
        file_type_filter=type_filter,
        user_id_filter=user_id_filter,
        users_list=users_list,
    )
