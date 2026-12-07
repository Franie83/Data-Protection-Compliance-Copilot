"""Session-authenticated JSON API for the React client.

Cookie-authenticated mutations require the session-bound X-CSRF-Token header.
Administrative account operations are backed by the Flask SQLAlchemy database.
"""
import hmac
import secrets

from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user, login_user, logout_user

from app import db
from app.models import AuditEvent, User

bp = Blueprint("api", __name__, url_prefix="/api")


def _csrf_token():
    token = session.get("api_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["api_csrf_token"] = token
    return token


def _require_csrf():
    expected = session.get("api_csrf_token", "")
    supplied = request.headers.get("X-CSRF-Token", "")
    return bool(expected and supplied and hmac.compare_digest(expected, supplied))


def _user_payload(user):
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "organization_name": user.profile_organization_name,
        "role": user.role,
        "is_active": bool(user.is_active),
    }


def _account_payload(user):
    payload = _user_payload(user)
    payload.update({
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "deactivated_at": user.deactivated_at.isoformat() if user.deactivated_at else None,
    })
    return payload


def _admin_guard():
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401
    if not current_user.is_admin:
        return jsonify({"error": "Administrator access is required."}), 403
    return None


def _valid_email(email):
    if not isinstance(email, str) or len(email) > 150 or any(ch.isspace() for ch in email):
        return False
    if email.count("@") != 1:
        return False
    local, domain = email.rsplit("@", 1)
    return bool(local and domain and "." in domain and not domain.startswith(".") and not domain.endswith("."))


def _record_account_event(event_type, user, details):
    event = AuditEvent(
        actor_id=current_user.id,
        event_type=event_type,
        entity_type="User",
        entity_id=str(user.id),
    )
    event.set_details(details)
    db.session.add(event)


@bp.get("/health")
def health():
    """Public liveness endpoint; does not expose infrastructure secrets."""
    return jsonify({"status": "ok", "service": "dpcc-flask-api"})


@bp.get("/auth/session")
def session_status():
    """Return the current authentication state and a CSRF token for the client."""
    authenticated = bool(current_user.is_authenticated)
    return jsonify({
        "authenticated": authenticated,
        "csrf_token": _csrf_token(),
        "user": _user_payload(current_user) if authenticated else None,
    })


@bp.post("/auth/login")
def api_login():
    """Authenticate a user and establish the standard Flask-Login session."""
    if not _require_csrf():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    email = str(data.get("email", "")).strip().lower()
    password = data.get("password", "")

    if not email or not isinstance(password, str) or not password:
        return jsonify({"error": "Email and password are required."}), 400

    user = User.query.filter_by(email=email).first()
    if user is None or not user.check_password(password):
        return jsonify({"error": "Invalid email or password."}), 401

    if not user.is_active:
        return jsonify({"error": "This account has been deactivated."}), 403

    login_user(user, remember=False, fresh=True)
    session["api_csrf_token"] = secrets.token_urlsafe(32)
    return jsonify({
        "authenticated": True,
        "csrf_token": session["api_csrf_token"],
        "user": _user_payload(user),
    })


@bp.post("/auth/logout")
def api_logout():
    """End the authenticated session after validating its CSRF token."""
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401
    if not _require_csrf():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    logout_user()
    session["api_csrf_token"] = secrets.token_urlsafe(32)
    return jsonify({
        "authenticated": False,
        "csrf_token": session["api_csrf_token"],
        "user": None,
    })


@bp.get("/admin/users")
def api_admin_users():
    """List database-backed accounts for authenticated administrators only."""
    denied = _admin_guard()
    if denied:
        return denied

    users = User.query.order_by(User.created_at.desc(), User.id.desc()).all()
    return jsonify({"users": [_account_payload(user) for user in users]})


@bp.post("/admin/users")
def api_admin_create_user():
    """Create a real Flask account; no client-side or in-memory user is created."""
    denied = _admin_guard()
    if denied:
        return denied
    if not _require_csrf():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    email = str(data.get("email", "")).strip().lower()
    full_name = str(data.get("full_name", "")).strip()
    organization_name = str(data.get("organization_name", "")).strip()
    role = data.get("role", "user")
    password = data.get("password", "")

    if not _valid_email(email):
        return jsonify({"error": "Enter a valid email address (maximum 150 characters)."}), 400
    if not full_name or len(full_name) > 100:
        return jsonify({"error": "Full name is required and must not exceed 100 characters."}), 400
    if len(organization_name) > 100:
        return jsonify({"error": "Organization name must not exceed 100 characters."}), 400
    if role not in {"admin", "user"}:
        return jsonify({"error": "Role must be either 'admin' or 'user'."}), 400
    if not isinstance(password, str) or len(password) < 12:
        return jsonify({"error": "An initial password of at least 12 characters is required."}), 400

    existing = User.query.filter(db.func.lower(User.email) == email).first()
    if existing:
        return jsonify({"error": "An account with this email address already exists."}), 409

    try:
        user = User(
            email=email,
            full_name=full_name,
            organization_name=organization_name or None,
            role=role,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        _record_account_event("account_created", user, {
            "target_user_id": user.id,
            "target_email": user.email,
            "target_role": user.role,
            "target_full_name": user.full_name,
        })
        db.session.commit()
        return jsonify({"user": _account_payload(user)}), 201
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to create DPCC account")
        return jsonify({"error": "The account could not be created. No changes were saved."}), 500


@bp.put("/admin/users/<int:user_id>")
def api_admin_update_user(user_id):
    """Update account profile and role while protecting administrator continuity."""
    denied = _admin_guard()
    if denied:
        return denied
    if not _require_csrf():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({"error": "User not found."}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    new_email = str(data.get("email", user.email)).strip().lower()
    new_name = str(data.get("full_name", user.full_name)).strip()
    new_org = str(data.get("organization_name", user.organization_name or "")).strip()
    new_role = data.get("role", user.role)

    if not _valid_email(new_email):
        return jsonify({"error": "Enter a valid email address (maximum 150 characters)."}), 400
    if not new_name or len(new_name) > 100:
        return jsonify({"error": "Full name is required and must not exceed 100 characters."}), 400
    if len(new_org) > 100:
        return jsonify({"error": "Organization name must not exceed 100 characters."}), 400
    if new_role not in {"admin", "user"}:
        return jsonify({"error": "Role must be either 'admin' or 'user'."}), 400

    duplicate = User.query.filter(
        db.func.lower(User.email) == new_email,
        User.id != user.id,
    ).first()
    if duplicate:
        return jsonify({"error": "Another account already uses this email address."}), 409

    if user.id == current_user.id and new_role != "admin":
        return jsonify({"error": "You cannot remove administrator access from your own account."}), 400

    if user.is_active and user.is_admin and new_role != "admin":
        active_admins = User.query.filter_by(role="admin", is_active=True).count()
        if active_admins <= 1:
            return jsonify({"error": "The last active administrator cannot be demoted."}), 400

    before = {
        "email": user.email,
        "full_name": user.full_name,
        "organization_name": user.organization_name,
        "role": user.role,
    }
    try:
        user.email = new_email
        user.full_name = new_name
        user.organization_name = new_org or None
        user.role = new_role
        _record_account_event("account_updated", user, {
            "target_user_id": user.id,
            "before": before,
            "after": {
                "email": user.email,
                "full_name": user.full_name,
                "organization_name": user.organization_name,
                "role": user.role,
            },
        })
        db.session.commit()
        return jsonify({"user": _account_payload(user)})
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to update DPCC account %s", user_id)
        return jsonify({"error": "The account could not be updated. No changes were saved."}), 500


@bp.post("/admin/users/<int:user_id>/deactivate")
def api_admin_deactivate_user(user_id):
    """Deactivate an account without deleting its records or history."""
    denied = _admin_guard()
    if denied:
        return denied
    if not _require_csrf():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({"error": "User not found."}), 404
    if user.id == current_user.id:
        return jsonify({"error": "You cannot deactivate your own administrator account."}), 400
    if not user.is_active:
        return jsonify({"user": _account_payload(user), "message": "Account is already deactivated."})

    if user.is_admin:
        active_admins = User.query.filter_by(role="admin", is_active=True).count()
        if active_admins <= 1:
            return jsonify({"error": "The last active administrator cannot be deactivated."}), 400

    try:
        user.deactivate()
        _record_account_event("account_deactivated", user, {
            "target_user_id": user.id,
            "target_email": user.email,
            "target_role": user.role,
            "target_full_name": user.full_name,
            "previous_is_active": True,
            "new_is_active": False,
            "deactivated_at": user.deactivated_at.isoformat(),
        })
        db.session.commit()
        return jsonify({"user": _account_payload(user)})
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to deactivate DPCC account %s", user_id)
        return jsonify({"error": "The account could not be deactivated. No changes were saved."}), 500


@bp.post("/admin/users/<int:user_id>/reactivate")
def api_admin_reactivate_user(user_id):
    """Reactivate an account while preserving its retained history."""
    denied = _admin_guard()
    if denied:
        return denied
    if not _require_csrf():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({"error": "User not found."}), 404
    if user.is_active:
        return jsonify({"user": _account_payload(user), "message": "Account is already active."})

    try:
        user.reactivate()
        _record_account_event("account_reactivated", user, {
            "target_user_id": user.id,
            "target_email": user.email,
            "target_role": user.role,
            "target_full_name": user.full_name,
            "previous_is_active": False,
            "new_is_active": True,
        })
        db.session.commit()
        return jsonify({"user": _account_payload(user)})
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to reactivate DPCC account %s", user_id)
        return jsonify({"error": "The account could not be reactivated. No changes were saved."}), 500
