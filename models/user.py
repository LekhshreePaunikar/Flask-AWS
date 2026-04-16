from datetime import datetime
from flask_login import UserMixin
from extensions import db, bcrypt


class User(UserMixin, db.Model):
    """
    Core user model.

    Designed to map directly to an AWS RDS PostgreSQL table.
    profile_image_url is intentionally a URL column - in phase 2
    it will hold an S3 presigned URL or CloudFront CDN URL.
    """

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="user")  # 'user' | 'admin'
    profile_image_url = db.Column(db.String(1000), nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    # One user → many files; cascade deletes if user is removed
    uploaded_files = db.relationship(
        "UploadedFile",
        backref="owner",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    # ── Password helpers ───────────────────────────────────────────────────────

    def set_password(self, plaintext: str) -> None:
        """Hash and store password. Never stores plaintext."""
        self.password_hash = bcrypt.generate_password_hash(plaintext).decode("utf-8")

    def check_password(self, plaintext: str) -> bool:
        return bcrypt.check_password_hash(self.password_hash, plaintext)

    # ── Role helpers ───────────────────────────────────────────────────────────

    def is_admin(self) -> bool:
        return self.role == "admin"

    # ── Computed properties ────────────────────────────────────────────────────

    @property
    def file_count(self) -> int:
        return self.uploaded_files.filter_by(is_deleted=False).count()

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email} role={self.role}>"
