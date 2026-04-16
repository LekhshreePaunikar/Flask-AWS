"""
app.py - Application factory.

Usage:
  Local dev:   python app.py
  Gunicorn:    gunicorn -c gunicorn_config.py wsgi:application
  Tests:       create_app(TestConfig)

Environment variable FLASK_ENV controls which config class is loaded:
  development (default) → DevelopmentConfig
  production            → ProductionConfig
"""
import logging
import os
from datetime import datetime

from flask import Flask, jsonify, redirect, render_template, url_for
from flask_login import current_user
from sqlalchemy import text
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config, get_config
from extensions import bcrypt, db, login_manager


def create_app(config_class=None) -> Flask:
    if config_class is None:
        config_class = get_config()

    app = Flask(__name__)
    app.config.from_object(config_class)

    # ── Logging ────────────────────────────────────────────────────────────────
    _configure_logging(app)

    # ── ProxyFix - must be applied before any request handling ────────────────
    # Enabled in production via config.PROXY_FIX=True so Flask correctly
    # reads client IP, HTTPS scheme, and host from ALB forwarded headers.
    if app.config.get("PROXY_FIX"):
        n = app.config.get("PROXY_FIX_NUM_PROXIES", 1)
        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=n, x_proto=n, x_host=n, x_prefix=n
        )
        app.logger.info("ProxyFix enabled (x_for=%d)", n)

    # ── Extensions ─────────────────────────────────────────────────────────────
    db.init_app(app)
    bcrypt.init_app(app)
    login_manager.init_app(app)

    # ── User loader ────────────────────────────────────────────────────────────
    from models.user import User

    @login_manager.user_loader
    def load_user(user_id: str):
        return User.query.get(int(user_id))

    # ── Blueprints ─────────────────────────────────────────────────────────────
    from controllers.auth import auth_bp
    from controllers.user import user_bp
    from controllers.admin import admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(admin_bp)

    # ── Routes ─────────────────────────────────────────────────────────────────

    @app.route("/")
    def index():
        if current_user.is_authenticated:
            if current_user.is_admin():
                return redirect(url_for("admin.dashboard"))
            return redirect(url_for("user.dashboard"))
        return redirect(url_for("auth.login"))

    @app.route("/health")
    def health():
        """
        ALB target group health check endpoint.

        Returns HTTP 200 with JSON {"status": "healthy"} when the app and
        database are reachable. Returns 503 on DB failure.

        This endpoint intentionally leaks no secrets, user data, or internal
        state - safe to leave open to the ALB health checker.
        """
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify(
                status="healthy",
                timestamp=datetime.utcnow().isoformat() + "Z",
                env=os.environ.get("FLASK_ENV", "development"),
            ), 200
        except Exception as exc:
            app.logger.error("Health check failed: %s", exc)
            return jsonify(status="unhealthy", reason="database_unreachable"), 503

    # ── Error handlers ─────────────────────────────────────────────────────────
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def too_large(e):
        return render_template("errors/413.html"), 413

    # ── DB init + seed ─────────────────────────────────────────────────────────
    with app.app_context():
        db.create_all()
        _seed_admin(app)

    return app


def _configure_logging(app: Flask) -> None:
    """Set up structured logging suitable for production (stdout → journald → CloudWatch)."""
    level = getattr(logging, app.config.get("LOG_LEVEL", "INFO").upper(), logging.INFO)

    # Root + werkzeug loggers
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    logging.getLogger("werkzeug").setLevel(
        logging.WARNING if not app.debug else logging.INFO
    )
    app.logger.setLevel(level)


def _seed_admin(app: Flask) -> None:
    """
    Create the initial admin account from environment variables.
    Idempotent - safe to run on every startup.
    """
    from models.user import User

    admin_email = app.config["ADMIN_EMAIL"]
    if User.query.filter_by(email=admin_email).first():
        return

    admin = User(
        username=app.config["ADMIN_USERNAME"],
        email=admin_email,
        role="admin",
    )
    admin.set_password(app.config["ADMIN_PASSWORD"])
    db.session.add(admin)
    db.session.commit()
    app.logger.info("Admin account seeded: %s", admin_email)


if __name__ == "__main__":
    application = create_app()
    application.run(
        host="0.0.0.0",
        port=application.config.get("APP_PORT", 5000),
        debug=application.debug,
    )
