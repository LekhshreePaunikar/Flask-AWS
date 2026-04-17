import os
from dotenv import load_dotenv

load_dotenv()


class Config:

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-key-change-before-production")
    TESTING = False

    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "postgresql://postgres:password@localhost:5432/filevault")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }

    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB limit
    ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "gif"}
    ALLOWED_MIMETYPES = {"application/pdf", "image/png", "image/jpeg", "image/gif"}

    STORAGE_MODE = os.environ.get("STORAGE_MODE", "local")
    LOCAL_UPLOAD_FOLDER = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "static", "uploads"
    )

    AWS_ACCESS_KEY_ID = os.environ.get("AWS_ACCESS_KEY_ID")
    AWS_SECRET_ACCESS_KEY = os.environ.get("AWS_SECRET_ACCESS_KEY")
    AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")
    S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")
    S3_PREFIX = os.environ.get("S3_PREFIX", "uploads")

    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass123!")
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")

    APP_PORT = int(os.environ.get("APP_PORT", 5000))
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")

    PROXY_FIX = os.environ.get("PROXY_FIX", "false").lower() == "true"
    PROXY_FIX_NUM_PROXIES = int(os.environ.get("PROXY_FIX_NUM_PROXIES", 1))


class DevelopmentConfig(Config):
    DEBUG = True
    STORAGE_MODE = os.environ.get("STORAGE_MODE", "local")
    LOG_LEVEL = "DEBUG"
    PROXY_FIX = False

    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_SECURE = False


class ProductionConfig(Config):
    DEBUG = False
    STORAGE_MODE = os.environ.get("STORAGE_MODE", "s3")

    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "pool_size": 5,
        "max_overflow": 10,
    }
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
    PROXY_FIX = True

    SESSION_COOKIE_SECURE = False
    SESSION_COOKIE_HTTPONLY = False
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = True

    @classmethod
    def validate(cls):
        if cls.SECRET_KEY == "dev-insecure-key-change-before-production":
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value in production. "
                "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
            )

_ENV_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": Config,
}


def get_config():
    env = os.environ.get("FLASK_ENV", "development").lower()
    cfg = _ENV_MAP.get(env, DevelopmentConfig)
    if hasattr(cfg, "validate"):
        cfg.validate()
    return cfg
