from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from extensions import db
from models.uploaded_file import UploadedFile
from models.user import User
from services import storage_service

user_bp = Blueprint("user", __name__, url_prefix="/user")

ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "gif"}
ALLOWED_MIMETYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/gif",
}


# ── Dashboard ──────────────────────────────────────────────────────────────────


@user_bp.route("/dashboard")
@login_required
def dashboard():
    recent = (
        UploadedFile.query.filter_by(user_id=current_user.id, is_deleted=False)
        .order_by(UploadedFile.uploaded_at.desc())
        .limit(10)
        .all()
    )
    total = UploadedFile.query.filter_by(
        user_id=current_user.id, is_deleted=False
    ).count()
    return render_template("user/dashboard.html", files=recent, total_files=total)


# ── File list ──────────────────────────────────────────────────────────────────


@user_bp.route("/files")
@login_required
def files():
    page = request.args.get("page", 1, type=int)
    type_filter = request.args.get("type", "")

    q = UploadedFile.query.filter_by(user_id=current_user.id, is_deleted=False)
    if type_filter in ("pdf", "image"):
        q = q.filter_by(file_type=type_filter)

    pagination = q.order_by(UploadedFile.uploaded_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    return render_template("user/files.html", files=pagination, file_type_filter=type_filter)


# ── Upload ─────────────────────────────────────────────────────────────────────


@user_bp.route("/upload", methods=["POST"])
@login_required
def upload():
    if "file" not in request.files:
        flash("No file part in the request.", "danger")
        return redirect(url_for("user.dashboard"))

    file = request.files["file"]
    if not file or file.filename == "":
        flash("No file selected.", "danger")
        return redirect(url_for("user.dashboard"))

    safe_name = secure_filename(file.filename)
    content_type = file.content_type or ""

    if not _allowed(safe_name, content_type):
        flash("Invalid file type. Only PDF, PNG, JPG, GIF are accepted.", "danger")
        return redirect(url_for("user.dashboard"))

    try:
        file_url, s3_key, stored_filename, file_size = storage_service.upload_file(
            file, safe_name, content_type, user_id=current_user.id
        )
    except Exception as exc:
        current_app.logger.exception("Upload failed")
        flash(f"Upload failed: {exc}", "danger")
        return redirect(url_for("user.dashboard"))

    record = UploadedFile(
        user_id=current_user.id,
        original_filename=safe_name,
        stored_filename=stored_filename,
        s3_key=s3_key,
        file_url=file_url,
        file_type="pdf" if content_type == "application/pdf" else "image",
        content_type=content_type,
        file_size=file_size,
    )
    db.session.add(record)
    db.session.commit()

    flash(f'"{safe_name}" uploaded successfully.', "success")
    return redirect(url_for("user.dashboard"))


# ── Download ───────────────────────────────────────────────────────────────────


@user_bp.route("/file/<int:file_id>/download")
@login_required
def download_file(file_id):
    record = UploadedFile.query.get_or_404(file_id)

    # OWNERSHIP CHECK — users can only download their own files.
    # Admin is the only exception; admin bypass is explicit.
    if record.user_id != current_user.id and not current_user.is_admin():
        abort(403)

    if current_app.config.get("STORAGE_MODE") == "s3" and record.s3_key:
        presigned = storage_service.generate_presigned_url(record.s3_key)
        if presigned:
            return redirect(presigned)
        flash("Could not generate a download link. Please try again.", "danger")
        return redirect(url_for("user.files"))

    # Local development: serve directly from uploads folder
    return send_from_directory(
        current_app.config["LOCAL_UPLOAD_FOLDER"],
        record.stored_filename,
        as_attachment=True,
        download_name=record.original_filename,
    )


# ── Delete (soft) ──────────────────────────────────────────────────────────────


@user_bp.route("/file/<int:file_id>/delete", methods=["POST"])
@login_required
def delete_file(file_id):
    record = UploadedFile.query.get_or_404(file_id)

    if record.user_id != current_user.id:
        abort(403)

    record.is_deleted = True
    db.session.commit()
    flash("File removed.", "success")
    return redirect(url_for("user.files"))


# ── Profile ────────────────────────────────────────────────────────────────────


@user_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        action = request.form.get("action")

        if action == "update_profile":
            _handle_profile_update()
        elif action == "change_password":
            _handle_password_change()

        return redirect(url_for("user.profile"))

    return render_template("user/profile.html")


def _handle_profile_update():
    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip().lower()

    if not username or len(username) < 3:
        flash("Username must be at least 3 characters.", "danger")
        return

    clash_user = User.query.filter_by(username=username).first()
    if clash_user and clash_user.id != current_user.id:
        flash("That username is already taken.", "danger")
        return

    clash_email = User.query.filter_by(email=email).first()
    if clash_email and clash_email.id != current_user.id:
        flash("That email is already in use.", "danger")
        return

    current_user.username = username
    current_user.email = email
    db.session.commit()
    flash("Profile updated.", "success")


def _handle_password_change():
    current_pw = request.form.get("current_password", "")
    new_pw = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")

    if not current_user.check_password(current_pw):
        flash("Current password is incorrect.", "danger")
        return
    if len(new_pw) < 8:
        flash("New password must be at least 8 characters.", "danger")
        return
    if new_pw != confirm:
        flash("New passwords do not match.", "danger")
        return

    current_user.set_password(new_pw)
    db.session.commit()
    flash("Password changed successfully.", "success")


# ── Internal ───────────────────────────────────────────────────────────────────


def _allowed(filename: str, content_type: str) -> bool:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in ALLOWED_EXTENSIONS and content_type in ALLOWED_MIMETYPES
