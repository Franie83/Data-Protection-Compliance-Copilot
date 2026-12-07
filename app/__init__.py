import os

import click
from pathlib import Path

from flask import Flask, flash, redirect, request, session, url_for
from flask_login import LoginManager, logout_user
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy

from config import config_by_name

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    """Load an authenticated user by primary key."""
    from app.models import User

    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


def create_app(config_name=None):
    """Create and configure the Flask application."""
    selected_config = (
        config_name
        or os.getenv("APP_ENV")
        or os.getenv("FLASK_ENV")
        or "development"
    ).lower()
    config_class = config_by_name.get(selected_config)
    if config_class is None:
        raise ValueError(f"Unsupported application environment: {selected_config}")

    project_root = Path(__file__).resolve().parent.parent
    instance_path = Path(
        os.getenv("INSTANCE_FOLDER", str(project_root / "instance"))
    ).expanduser().resolve()

    # SQLite stores its development database under this directory. Ensure the
    # instance path exists before SQLAlchemy or Alembic attempts to connect.
    instance_path.mkdir(parents=True, exist_ok=True)

    app = Flask(__name__, instance_path=str(instance_path), instance_relative_config=True)
    app.config.from_object(config_class)

    if selected_config == "production" and not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY must be configured in production.")

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)

    # Create only storage directories. Database schema changes belong to
    # Flask-Migrate/Alembic deployment migrations, not application startup.
    for setting in ("UPLOAD_FOLDER", "REGULATIONS_FOLDER"):
        os.makedirs(app.config[setting], exist_ok=True)

    from app.routes.main import bp as main_bp
    from app.routes.auth import bp as auth_bp
    from app.routes.upload import bp as upload_bp
    from app.routes.chat import bp as chat_bp
    from app.routes.analysis import bp as analysis_bp
    from app.routes.admin import bp as admin_bp
    from app.routes.api import bp as api_bp
    from app.routes.regulations import bp as regulations_bp
    from app.routes.assessments import bp as assessments_bp
    from app.routes.payments import bp as payments_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(upload_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(regulations_bp)
    app.register_blueprint(assessments_bp)
    app.register_blueprint(payments_bp)

    @app.before_request
    def enforce_active_account():
        """Invalidate sessions belonging to accounts deactivated elsewhere."""
        user_id = session.get("_user_id")
        if not user_id:
            return None

        from app.models import User

        try:
            user = db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

        # Flask-Login's own request hook filters inactive users before this
        # hook runs, so current_user cannot be used to detect this condition.
        if user is None or user.is_active:
            return None

        logout_user()
        flash(
            "This account has been deactivated. Contact the platform administrator for assistance.",
            "warning",
        )

        if request.endpoint == "auth.login":
            return None

        if request.endpoint and request.endpoint.startswith("api."):
            return None

        return redirect(url_for("auth.login"))

    @app.cli.command("create-admin")
    def create_first_admin():
        """Interactively bootstrap the first active platform administrator."""
        from app.models import User

        if User.query.filter_by(role="admin", is_active=True).count():
            raise click.ClickException(
                "An active administrator already exists. Use the authenticated account-management interface."
            )

        email = click.prompt("Administrator email").strip().lower()
        full_name = click.prompt("Administrator full name").strip()
        password = click.prompt(
            "Initial administrator password",
            hide_input=True,
            confirmation_prompt=True,
        )

        if (
            not email
            or len(email) > 150
            or email.count("@") != 1
            or any(character.isspace() for character in email)
            or "." not in email.rsplit("@", 1)[-1]
        ):
            raise click.ClickException("A valid email address is required.")
        if not full_name or len(full_name) > 100:
            raise click.ClickException("Full name is required and must not exceed 100 characters.")
        if len(password) < 12:
            raise click.ClickException("The initial password must contain at least 12 characters.")

        existing = User.query.filter(db.func.lower(User.email) == email).first()
        if existing:
            raise click.ClickException("An account with this email address already exists.")

        administrator = User(
            email=email,
            full_name=full_name,
            role="admin",
        )
        administrator.set_password(password)
        db.session.add(administrator)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise click.ClickException("Administrator account creation failed.")

        click.echo("The first platform administrator was created successfully.")
        click.echo(f"Administrator email: {administrator.email}")

    @app.cli.command("create-super-admin")
    def create_first_super_admin():
        """Bootstrap the first platform-wide Super Administrator account."""
        from app.models import User

        if User.query.filter_by(role="super_admin", is_active=True).count():
            raise click.ClickException(
                "An active Super Administrator already exists. Use the authenticated Super Admin console."
            )

        email = click.prompt("Super Administrator email").strip().lower()
        full_name = click.prompt("Super Administrator full name").strip()
        password = click.prompt(
            "Initial Super Administrator password",
            hide_input=True,
            confirmation_prompt=True,
        )

        if (
            not email
            or len(email) > 150
            or email.count("@") != 1
            or any(character.isspace() for character in email)
            or "." not in email.rsplit("@", 1)[-1]
        ):
            raise click.ClickException("A valid email address is required.")
        if not full_name or len(full_name) > 100:
            raise click.ClickException("Full name is required and must not exceed 100 characters.")
        if len(password) < 12:
            raise click.ClickException("The initial password must contain at least 12 characters.")

        existing = User.query.filter(db.func.lower(User.email) == email).first()
        if existing:
            raise click.ClickException("An account with this email address already exists.")

        administrator = User(
            email=email,
            full_name=full_name,
            role="super_admin",
        )
        administrator.set_password(password)
        db.session.add(administrator)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise click.ClickException("Super Administrator account creation failed.")

        click.echo("The first Super Administrator account was created successfully.")
        click.echo(f"Super Administrator email: {administrator.email}")

    @app.context_processor
    def inject_debug():
        return {"debug": app.debug}

    return app
