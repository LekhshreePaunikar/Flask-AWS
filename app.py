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

    _configure_logging(app)

    if app.config.get("PROXY_FIX"):
        n = app.config.get("PROXY_FIX_NUM_PROXIES", 1)
        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=n, x_proto=n, x_host=n, x_prefix=n
        )
        app.logger.info("ProxyFix enabled (x_for=%d)", n)

    db.init_app(app)
    bcrypt.init_app(app)
    login_manager.init_app(app)

    from models.user import User

    @login_manager.user_loader
    def load_user(user_id: str):
        return User.query.get(int(user_id))

    from controllers.auth import auth_bp
    from controllers.user import user_bp
    from controllers.admin import admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(admin_bp)


    @app.route("/")
    def index():
        if current_user.is_authenticated:
            if current_user.is_admin():
                return redirect(url_for("admin.dashboard"))
            return redirect(url_for("user.dashboard"))
        return redirect(url_for("auth.login"))

    @app.route("/health")
    def health():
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

    @app.errorhandler(403)
    def forbidden(e):
        return "403 Forbidden", 403
    
    @app.errorhandler(404)
    def not_found(e):
        return "404 Not Found", 404
    
    @app.errorhandler(413)
    def too_large(e):
        return "413 Payload Too Large", 413

    with app.app_context():
        db.create_all()
        _seed_admin(app)

    return app


def _configure_logging(app: Flask) -> None:
    level = getattr(logging, app.config.get("LOG_LEVEL", "INFO").upper(), logging.INFO)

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
        port=application.config.get("APP_PORT", 8000),
        debug=application.debug,
    )
