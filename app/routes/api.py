"""Versioned JSON API foundation for the React client.

Authentication uses Flask-Login's signed, HTTP-only session cookie. Mutating
cookie-authenticated requests require the session-bound X-CSRF-Token header.
"""
import hmac
import secrets

from flask import Blueprint, jsonify, request, session
from flask_login import current_user, login_user, logout_user

from app.models import User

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

    data = request.get_json(silent=True) or {}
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
