"""Session-authenticated JSON API for the React client.

Cookie-authenticated mutations require the session-bound X-CSRF-Token header.
Administrative account operations are backed by the Flask SQLAlchemy database.
"""
import hashlib
import hmac
import os
import secrets
import uuid

from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user, login_user, logout_user
from werkzeug.utils import secure_filename

from app import db
from app.models import AuditEvent, Document, User
from app.services.document_parser import DocumentParser
from app.services.vector_store import VectorStoreManager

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


def _demo_logins_available():
    """Allow demo shortcuts only for loopback clients in local development.

    Express overwrites X-Forwarded-For with the actual socket peer address
    before proxying, so a remote browser cannot spoof a loopback address.
    """
    forwarded_for = request.headers.get("X-Forwarded-For", "").split(",", 1)[0].strip()
    client_address = forwarded_for or request.remote_addr
    return bool(
        current_app.debug
        and current_app.config.get("ENABLE_DEMO_LOGINS", False)
        and client_address in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
    )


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


def _super_admin_guard():
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401
    if not current_user.is_super_admin:
        return jsonify({"error": "Super Administrator access is required."}), 403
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
        "demo_logins_enabled": _demo_logins_available(),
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


@bp.post("/auth/demo-login")
def api_demo_login():
    """Sign into an isolated local test account without exposing credentials."""
    if not _demo_logins_available():
        return jsonify({"error": "Development quick access is disabled."}), 404
    if not _require_csrf():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400
    if current_user.is_authenticated:
        return jsonify({"error": "Sign out before switching to a demo account."}), 409

    data = request.get_json(silent=True)
    role = data.get("role") if isinstance(data, dict) else None
    if not isinstance(role, str):
        return jsonify({"error": "Choose a supported demo role."}), 400

    demo_accounts = {
        "super_admin": {
            "email": "quick-super-admin@dpcc.test",
            "full_name": "DPCC Quick Access Super Administrator",
        },
        "admin": {
            "email": "quick-admin@dpcc.test",
            "full_name": "DPCC Quick Access Administrator",
        },
        "user": {
            "email": "quick-user@dpcc.test",
            "full_name": "DPCC Quick Access User",
        },
    }
    account = demo_accounts.get(role)
    if account is None:
        return jsonify({"error": "Choose a supported demo role."}), 400

    user = User.query.filter_by(email=account["email"]).first()
    if user is None:
        user = User(
            email=account["email"],
            full_name=account["full_name"],
            organization_name="DPCC Local Test Organisation",
            role=role,
        )
        user.set_password(secrets.token_urlsafe(32))
        try:
            db.session.add(user)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Unable to provision local DPCC demo account")
            return jsonify({"error": "The local demo account could not be prepared."}), 500
    elif user.role != role or not user.is_active:
        return jsonify({
            "error": "The reserved demo account exists but is inactive or has a different role. An administrator must review it."
        }), 409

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



def _document_payload(document, include_content=True):
    """Return a safe, stable document representation for the React workspace."""
    payload = {
        "id": document.id,
        "filename": document.filename,
        "status": document.status,
        "filetype": document.filetype,
        "policy_type": document.policy_type,
        "framework": document.framework,
        "uploadedAt": document.created_at.isoformat() if document.created_at else None,
        "created_at": document.created_at.isoformat() if document.created_at else None,
        "content_sha256": document.content_sha256,
    }
    if include_content:
        payload["content"] = document.parsed_text or ""
    return payload


def _document_access_query():
    """Administrators can review all workspace documents; members see their own."""
    query = Document.query.filter_by(filetype="policy")
    if not current_user.is_admin:
        query = query.filter_by(user_id=current_user.id)
    return query


def _document_storage_directory():
    directory = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(directory, exist_ok=True)
    return directory


@bp.get("/documents")
def api_list_documents():
    """List persistent policy documents visible to the authenticated account."""
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401

    documents = _document_access_query().filter(
        Document.status != "archived"
    ).order_by(
        Document.created_at.desc(), Document.id.desc()
    ).all()
    return jsonify([_document_payload(document) for document in documents])


@bp.post("/documents")
def api_create_document():
    """Persist a policy document from text JSON or an uploaded supported file."""
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401
    if not _require_csrf():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    uploaded_file = request.files.get("file")
    data = request.get_json(silent=True) if not uploaded_file else None
    storage_path = None

    if uploaded_file:
        original_filename = secure_filename(uploaded_file.filename or "")
        if not original_filename:
            return jsonify({"error": "A valid filename is required."}), 400
        if not DocumentParser.allowed_file(original_filename):
            return jsonify({"error": "Unsupported file format. Use PDF, DOCX, XLSX, XLS or CSV."}), 400
        file_extension = os.path.splitext(original_filename)[1].lower()
        storage_name = f"{uuid.uuid4().hex}{file_extension}"
        storage_path = os.path.join(_document_storage_directory(), storage_name)
        try:
            uploaded_file.save(storage_path)
            raw_text = DocumentParser.extract_text(storage_path)
            with open(storage_path, "rb") as stored_file:
                content_hash = hashlib.sha256(stored_file.read()).hexdigest()
        except Exception as exc:
            if storage_path and os.path.exists(storage_path):
                os.remove(storage_path)
            current_app.logger.warning("Policy document extraction failed: %s", exc)
            return jsonify({"error": "The document could not be read. Check that it is a valid supported file."}), 400
        policy_type = request.form.get("policy_type") or None
        if policy_type not in (None, "external_privacy_policy", "internal_data_protection_policy"):
            os.remove(storage_path)
            return jsonify({"error": "Invalid policy type."}), 400
    else:
        if not isinstance(data, dict):
            return jsonify({"error": "Provide a document file or a JSON document payload."}), 400
        original_filename = secure_filename(str(data.get("filename", "")))
        content = data.get("content", "")
        policy_type = data.get("policy_type")
        if not original_filename:
            return jsonify({"error": "Filename is required."}), 400
        if not DocumentParser.allowed_file(original_filename):
            return jsonify({"error": "Unsupported file format. Use PDF, DOCX, XLSX, XLS or CSV."}), 400
        if not isinstance(content, str):
            return jsonify({"error": "Document content must be text."}), 400
        if policy_type not in (None, "", "external_privacy_policy", "internal_data_protection_policy"):
            return jsonify({"error": "Invalid policy type."}), 400
        raw_text = content.strip()
        # The current React editor submits text, not binary DOCX/PDF bytes.
        # Store its UTF-8 text privately while retaining the display filename.
        storage_name = f"{uuid.uuid4().hex}.txt"
        storage_path = os.path.join(_document_storage_directory(), storage_name)
        encoded_content = content.encode("utf-8")
        with open(storage_path, "wb") as stored_file:
            stored_file.write(encoded_content)
        content_hash = hashlib.sha256(encoded_content).hexdigest()

    document = Document(
        user_id=current_user.id,
        organization_id=current_user.organization_id,
        filename=original_filename,
        filepath=storage_path,
        filetype="policy",
        policy_type=policy_type or None,
        parsed_text=raw_text,
        content_sha256=content_hash,
        status="processed",
    )
    try:
        db.session.add(document)
        db.session.flush()
        event = AuditEvent(
            organization_id=document.organization_id,
            actor_id=current_user.id,
            event_type="document_uploaded",
            entity_type="Document",
            entity_id=str(document.id),
        )
        event.set_details({
            "filename": document.filename,
            "filetype": document.filetype,
            "policy_type": document.policy_type,
            "content_sha256": document.content_sha256,
            "is_blank": not bool((document.parsed_text or "").strip()),
        })
        db.session.add(event)
        db.session.commit()
        return jsonify(_document_payload(document)), 201
    except Exception:
        db.session.rollback()
        if storage_path and os.path.exists(storage_path):
            os.remove(storage_path)
        current_app.logger.exception("Unable to save policy document")
        return jsonify({"error": "The document could not be saved. No database changes were retained."}), 500


@bp.delete("/documents/<int:document_id>")
def api_archive_document(document_id):
    """Archive a policy document without deleting its file or history."""
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401
    if not _require_csrf():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    document = _document_access_query().filter_by(id=document_id).first()
    if document is None:
        return jsonify({"error": "Document not found."}), 404
    if document.status == "archived":
        return jsonify({"document": _document_payload(document), "message": "Document is already archived."})

    try:
        VectorStoreManager().archive_document_records(document.id)
        document.status = "archived"
        event = AuditEvent(
            organization_id=document.organization_id,
            actor_id=current_user.id,
            event_type="document_archived",
            entity_type="Document",
            entity_id=str(document.id),
        )
        event.set_details({
            "filename": document.filename,
            "filetype": document.filetype,
            "policy_type": document.policy_type,
            "content_sha256": document.content_sha256,
        })
        db.session.add(event)
        db.session.commit()
        return jsonify({"document": _document_payload(document)})
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to archive policy document %s", document_id)
        return jsonify({"error": "The document could not be archived. No database changes were saved."}), 500


@bp.get("/admin/users")
def api_admin_users():
    """List database-backed accounts for authenticated administrators only."""
    denied = _admin_guard()
    if denied:
        return denied

    query = User.query
    if not current_user.is_super_admin:
        query = query.filter_by(role="user")
    users = query.order_by(User.created_at.desc(), User.id.desc()).all()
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
    if not isinstance(role, str) or role not in {"admin", "user", "super_admin"}:
        return jsonify({"error": "Choose a supported account role."}), 400
    if role in {"admin", "super_admin"} and not current_user.is_super_admin:
        return jsonify({"error": "Only a Super Administrator can create administrator accounts."}), 403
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
    if not isinstance(new_role, str) or new_role not in {"admin", "user", "super_admin"}:
        return jsonify({"error": "Choose a supported account role."}), 400
    if new_role in {"admin", "super_admin"} and not current_user.is_super_admin:
        return jsonify({"error": "Only a Super Administrator can assign administrator roles."}), 403
    if not current_user.is_super_admin and (user.role != "user" or new_role != "user"):
        return jsonify({"error": "Only a Super Administrator can manage Admin accounts."}), 403

    duplicate = User.query.filter(
        db.func.lower(User.email) == new_email,
        User.id != user.id,
    ).first()
    if duplicate:
        return jsonify({"error": "Another account already uses this email address."}), 409

    if user.id == current_user.id and new_role != user.role:
        return jsonify({"error": "You cannot change your own account role."}), 400

    if user.is_active and user.role == "admin" and new_role != "admin":
        active_admins = User.query.filter_by(role="admin", is_active=True).count()
        if active_admins <= 1:
            return jsonify({"error": "The last active administrator cannot be demoted."}), 400
    if user.is_active and user.role == "super_admin" and new_role != "super_admin":
        active_super_admins = User.query.filter_by(role="super_admin", is_active=True).count()
        if active_super_admins <= 1:
            return jsonify({"error": "The last active Super Administrator cannot be demoted."}), 400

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
    if user.role != "user" and not current_user.is_super_admin:
        return jsonify({"error": "Only a Super Administrator can manage Admin accounts."}), 403
    if not user.is_active:
        return jsonify({"user": _account_payload(user), "message": "Account is already deactivated."})

    if user.role == "admin":
        active_admins = User.query.filter_by(role="admin", is_active=True).count()
        if active_admins <= 1:
            return jsonify({"error": "The last active administrator cannot be deactivated."}), 400
    if user.role == "super_admin":
        active_super_admins = User.query.filter_by(role="super_admin", is_active=True).count()
        if active_super_admins <= 1:
            return jsonify({"error": "The last active Super Administrator cannot be deactivated."}), 400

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
    if user.role != "user" and not current_user.is_super_admin:
        return jsonify({"error": "Only a Super Administrator can manage Admin accounts."}), 403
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
