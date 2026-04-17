import os
import uuid

import boto3
from botocore.exceptions import ClientError
from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename


def upload_file(
    file_obj: FileStorage,
    original_filename: str,
    content_type: str,
    user_id: int = None,
) -> tuple:

    if current_app.config.get("STORAGE_MODE") == "s3":
        return _upload_to_s3(file_obj, original_filename, content_type, user_id)
    return _upload_to_local(file_obj, original_filename, content_type)


def generate_presigned_url(s3_key: str, expiration: int = 3600) -> str | None:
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
    if current_app.config.get("STORAGE_MODE") == "s3" and s3_key:
        _delete_from_s3(s3_key)
    else:
        _delete_from_local(stored_filename)


def _s3_client():
    kwargs = {"region_name": current_app.config.get("AWS_REGION", "ap-south-1")}

    key_id = current_app.config.get("AWS_ACCESS_KEY_ID")
    secret = current_app.config.get("AWS_SECRET_ACCESS_KEY")
    if key_id and secret:
        kwargs["aws_access_key_id"] = key_id
        kwargs["aws_secret_access_key"] = secret

    return boto3.client("s3", **kwargs)



def _upload_to_s3(
    file_obj: FileStorage,
    original_filename: str,
    content_type: str,
    user_id: int | None,
) -> tuple[str, str, str, int]:
    ext = _safe_extension(original_filename)
    stored_filename = f"{uuid.uuid4().hex}{ext}"

    prefix = current_app.config.get("S3_PREFIX", "uploads")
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
            "ServerSideEncryption": "AES256",
        },
    )

    file_url = f"https://{bucket}.s3.{region}.amazonaws.com/{s3_key}"
    return file_url, s3_key, stored_filename, file_size


def _delete_from_s3(s3_key: str) -> None:
    s3 = _s3_client()
    s3.delete_object(
        Bucket=current_app.config["S3_BUCKET_NAME"],
        Key=s3_key,
    )



def _upload_to_local(
    file_obj: FileStorage,
    original_filename: str,
    content_type: str,
) -> tuple[str, None, str, int]:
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


def _safe_extension(filename: str) -> str:
    _, ext = os.path.splitext(secure_filename(filename))
    return ext.lower()
