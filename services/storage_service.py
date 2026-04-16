"""
Storage Service - S3 / local abstraction layer.

All file I/O goes through this module.
Route handlers call only: upload_file(), generate_presigned_url(), delete_file().

IAM Role behaviour (production):
  boto3 uses the EC2 instance profile credential chain automatically when
  AWS_ACCESS_KEY_ID is not set in the environment. The _s3_client() function
  below only injects explicit credentials when both env vars are present,
  so on EC2 with an IAM role attached, no credential config is needed at all.

S3 key structure:  {S3_PREFIX}/{user_id}/{uuid}.ext
  e.g.  uploads/42/3f8a1c2b9d.pdf
  This keeps each user's files in their own logical "folder" in S3, which
  makes per-user lifecycle policies and IAM scoping straightforward later.

Phase 2 migration from local → S3:
  Set STORAGE_MODE=s3 and S3_BUCKET_NAME in your environment.
  No route handler changes needed.
"""
import os
import uuid

import boto3
from botocore.exceptions import ClientError
from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename


# ── Public API ─────────────────────────────────────────────────────────────────


def upload_file(
    file_obj: FileStorage,
    original_filename: str,
    content_type: str,
    user_id: int = None,
) -> tuple:
    """
    Upload a file to the configured storage backend.

    Args:
        file_obj:          Werkzeug FileStorage object (from request.files)
        original_filename: Sanitised original filename
        content_type:      MIME type string
        user_id:           Owner's user ID - used as S3 key prefix segment

    Returns:
        (file_url, s3_key, stored_filename, file_size_bytes)
        s3_key is None when using local storage.
    """
    if current_app.config.get("STORAGE_MODE") == "s3":
        return _upload_to_s3(file_obj, original_filename, content_type, user_id)
    return _upload_to_local(file_obj, original_filename, content_type)


def generate_presigned_url(s3_key: str, expiration: int = 3600) -> str | None:
    """
    Generate a time-limited presigned URL for a private S3 object.

    Used on every download request so files in the private bucket can be
    accessed securely without exposing the bucket publicly.

    Returns None on failure - callers should handle gracefully.
    """
    s3 = _s3_client()
    try:
        return s3.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": current_app.config["S3_BUCKET_NAME"],
                "Key": s3_key,
            },
            ExpiresIn=expiration,
        )
    except ClientError:
        current_app.logger.exception("Failed to generate presigned URL for %s", s3_key)
        return None


def delete_file(s3_key: str | None, stored_filename: str) -> None:
    """
    Hard-delete a file from S3 or local storage.
    The application currently uses soft-delete (is_deleted flag).
    Call this function if/when you implement a hard-purge job.
    """
    if current_app.config.get("STORAGE_MODE") == "s3" and s3_key:
        _delete_from_s3(s3_key)
    else:
        _delete_from_local(stored_filename)


# ── boto3 client factory ───────────────────────────────────────────────────────


def _s3_client():
    """
    Return a boto3 S3 client.

    Credential resolution order:
      1. If AWS_ACCESS_KEY_ID + AWS_SECRET_ACCESS_KEY are both set (local dev /
         explicit override), use them.
      2. Otherwise, boto3 uses its default credential chain:
           → EC2 IAM instance profile (production)
           → ~/.aws/credentials (local dev without explicit keys)
           → AWS_PROFILE env var

    This means EC2 instances with an IAM role attached require ZERO credential
    configuration - boto3 fetches a short-lived token from the instance metadata
    service automatically.
    """
    kwargs = {"region_name": current_app.config.get("AWS_REGION", "ap-south-1")}

    key_id = current_app.config.get("AWS_ACCESS_KEY_ID")
    secret = current_app.config.get("AWS_SECRET_ACCESS_KEY")
    if key_id and secret:
        # Explicit credentials - used in local dev when testing against real S3.
        # On EC2 with an IAM role these are intentionally NOT set.
        kwargs["aws_access_key_id"] = key_id
        kwargs["aws_secret_access_key"] = secret

    return boto3.client("s3", **kwargs)


# ── S3 backend ─────────────────────────────────────────────────────────────────


def _upload_to_s3(
    file_obj: FileStorage,
    original_filename: str,
    content_type: str,
    user_id: int | None,
) -> tuple[str, str, str, int]:
    ext = _safe_extension(original_filename)
    stored_filename = f"{uuid.uuid4().hex}{ext}"

    prefix = current_app.config.get("S3_PREFIX", "uploads")
    # Include user_id in the key for per-user scoping and future lifecycle policies
    if user_id is not None:
        s3_key = f"{prefix}/{user_id}/{stored_filename}"
    else:
        s3_key = f"{prefix}/{stored_filename}"

    bucket = current_app.config["S3_BUCKET_NAME"]
    region = current_app.config.get("AWS_REGION", "ap-south-1")

    file_obj.seek(0, 2)
    file_size = file_obj.tell()
    file_obj.seek(0)

    s3 = _s3_client()
    s3.upload_fileobj(
        file_obj,
        bucket,
        s3_key,
        ExtraArgs={
            "ContentType": content_type,
            # No ACL - bucket blocks all public access.
            # Downloads are served via generate_presigned_url() only.
            "ServerSideEncryption": "AES256",
        },
    )

    # Store the plain S3 URL as a stable identifier in the DB.
    # At download time this is *not* used directly - instead we call
    # generate_presigned_url(s3_key) to produce a short-lived signed URL.
    file_url = f"https://{bucket}.s3.{region}.amazonaws.com/{s3_key}"
    return file_url, s3_key, stored_filename, file_size


def _delete_from_s3(s3_key: str) -> None:
    s3 = _s3_client()
    s3.delete_object(
        Bucket=current_app.config["S3_BUCKET_NAME"],
        Key=s3_key,
    )


# ── Local backend ──────────────────────────────────────────────────────────────


def _upload_to_local(
    file_obj: FileStorage,
    original_filename: str,
    content_type: str,
) -> tuple[str, None, str, int]:
    """
    Development fallback - saves to static/uploads/.
    This code path is never reached in production (STORAGE_MODE=s3).
    """
    upload_folder = current_app.config["LOCAL_UPLOAD_FOLDER"]
    os.makedirs(upload_folder, exist_ok=True)

    ext = _safe_extension(original_filename)
    stored_filename = f"{uuid.uuid4().hex}{ext}"
    file_path = os.path.join(upload_folder, stored_filename)

    file_obj.seek(0, 2)
    file_size = file_obj.tell()
    file_obj.seek(0)

    file_obj.save(file_path)

    file_url = f"/static/uploads/{stored_filename}"
    return file_url, None, stored_filename, file_size


def _delete_from_local(stored_filename: str) -> None:
    upload_folder = current_app.config["LOCAL_UPLOAD_FOLDER"]
    path = os.path.join(upload_folder, stored_filename)
    if os.path.exists(path):
        os.remove(path)


# ── Utilities ──────────────────────────────────────────────────────────────────


def _safe_extension(filename: str) -> str:
    """Return the lowercased file extension, e.g. '.pdf'."""
    _, ext = os.path.splitext(secure_filename(filename))
    return ext.lower()
