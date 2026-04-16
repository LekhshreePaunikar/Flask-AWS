"""
config.py - Environment-aware application configuration.

Three classes:
  Config          base (shared settings, safe defaults)
  DevelopmentConfig   local dev - debug on, insecure cookies OK, local storage
  ProductionConfig    AWS - debug off, secure cookies, ProxyFix for ALB, S3 storage

The factory in app.py selects the class based on FLASK_ENV:
  FLASK_ENV=development  → DevelopmentConfig  (default)
  FLASK_ENV=production   → ProductionConfig

All secrets come exclusively from environment variables.
Never commit a .env file with real credentials.
"""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Shared base - values safe for both environments."""

    # ── Flask ──────────────────────────────────────────────────────────────────
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-key-change-before-production")
    TESTING = False

    # ── Database ───────────────────────────────────────────────────────────────
    # Phase 1: postgresql://postgres:pass@localhost:5432/filevault
    # Phase 2: postgresql://user:pass@<rds-endpoint>:5432/filevault
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "postgresql://postgres:password@localhost:5432/filevault"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,   # survives RDS idle-connection drops
        "pool_recycle": 300,     # recycle connections every 5 min
        # pool_size and max_overflow are PostgreSQL-only; not set here so
        # SQLite (used in tests) doesn't error. ProductionConfig adds them.
    }

    # ── File Upload ────────────────────────────────────────────────────────────
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB hard limit (nginx mirrors this)
    ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "gif"}
    ALLOWED_MIMETYPES = {"application/pdf", "image/png", "image/jpeg", "image/gif"}

    # ── Storage ────────────────────────────────────────────────────────────────
    # 'local' → static/uploads/  (development only)
    # 's3'    → AWS S3 bucket    (production)
    STORAGE_MODE = os.environ.get("STORAGE_MODE", "local")
    LOCAL_UPLOAD_FOLDER = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "static", "uploads"
    )

    # ── AWS / S3 ───────────────────────────────────────────────────────────────
    # AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY:
    #   • Set in local dev if you want to test S3 directly.
    #   • On EC2: leave unset - boto3 uses the IAM instance profile automatically.
    #   • NEVER commit these values to source control.
    AWS_ACCESS_KEY_ID = os.environ.get("AWS_ACCESS_KEY_ID")
    AWS_SECRET_ACCESS_KEY = os.environ.get("AWS_SECRET_ACCESS_KEY")
    AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")
    S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")
    # S3 key prefix: uploads/{user_id}/{uuid}.ext
    S3_PREFIX = os.environ.get("S3_PREFIX", "uploads")

    # ── Admin Seed ─────────────────────────────────────────────────────────────
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass123!")
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")

    # ── Runtime ────────────────────────────────────────────────────────────────
    APP_PORT = int(os.environ.get("APP_PORT", 5000))
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")

    # ── Proxy / ALB ────────────────────────────────────────────────────────────
    # Set True in production - enables werkzeug ProxyFix so Flask sees real
    # client IPs and correct scheme (https) when behind ALB.
    PROXY_FIX = os.environ.get("PROXY_FIX", "false").lower() == "true"
    PROXY_FIX_NUM_PROXIES = int(os.environ.get("PROXY_FIX_NUM_PROXIES", 1))


class DevelopmentConfig(Config):
    """Local development - permissive, no HTTPS required."""
    DEBUG = True
    STORAGE_MODE = os.environ.get("STORAGE_MODE", "local")
    LOG_LEVEL = "DEBUG"
    PROXY_FIX = False

    # Cookies do not require HTTPS in dev
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_SECURE = False


class ProductionConfig(Config):
    """AWS production - hardened, S3 storage, ProxyFix active."""
    DEBUG = False
    STORAGE_MODE = os.environ.get("STORAGE_MODE", "s3")

    # PostgreSQL-specific pool settings - not compatible with SQLite
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "pool_size": 5,
        "max_overflow": 10,
    }
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
    PROXY_FIX = True

    # Secure cookies - only transmitted over HTTPS.
    # ALB terminates TLS; behind the ALB, traffic is HTTP, but the original
    # scheme header (X-Forwarded-Proto: https) is preserved via ProxyFix.
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = True

    # Require a real SECRET_KEY in production; fail fast if the default is used.
    @classmethod
    def validate(cls):
        if cls.SECRET_KEY == "dev-insecure-key-change-before-production":
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value in production. "
                "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
            )


# ── Config selector ────────────────────────────────────────────────────────────

_ENV_MAP = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": Config,  # tests pass their own config
}


def get_config():
    """Return the config class matching the current FLASK_ENV."""
    env = os.environ.get("FLASK_ENV", "development").lower()
    cfg = _ENV_MAP.get(env, DevelopmentConfig)
    if hasattr(cfg, "validate"):
        cfg.validate()
    return cfg
