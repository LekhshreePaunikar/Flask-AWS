from datetime import datetime
from extensions import db


class UploadedFile(db.Model):

    __tablename__ = "uploaded_files"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    s3_key = db.Column(db.String(500), nullable=True)
    file_url = db.Column(db.String(2000), nullable=False)
    file_type = db.Column(db.String(20), nullable=False)
    content_type = db.Column(db.String(100), nullable=True)
    file_size = db.Column(db.BigInteger, nullable=True)
    uploaded_at = db.Column(
        db.DateTime, default=datetime.utcnow, nullable=False, index=True
    )
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)


    @property
    def file_size_display(self) -> str:
        if self.file_size is None:
            return "Unknown"
        size = float(self.file_size)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "original_filename": self.original_filename,
            "file_type": self.file_type,
            "content_type": self.content_type,
            "file_size": self.file_size,
            "file_url": self.file_url,
            "uploaded_at": self.uploaded_at.isoformat(),
        }

    def __repr__(self) -> str:
        return f"<UploadedFile id={self.id} name={self.original_filename} user={self.user_id}>"
