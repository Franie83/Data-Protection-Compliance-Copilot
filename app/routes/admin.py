import os
import secrets
import hmac

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    current_app,
    session,
)
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from app import db
from app.models import AuditEvent, Document, User
from app.services.document_parser import DocumentParser
from app.services.vector_store import VectorStoreManager

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _require_account_csrf():
    """Reject cross-site or forged account-management POST requests."""
    expected = session.get("account_management_csrf")
    supplied = request.form.get("csrf_token", "")
    if not expected or not supplied or not hmac.compare_digest(expected, supplied):
        abort(400, description="Invalid or missing account-management security token.")


@bp.before_request
@login_required
def restrict_to_admins():
    """Block non-administrators from regulatory administration."""
    if not current_user.is_admin:
        abort(403)


@bp.route("/users", methods=["GET"])
def users():
    """List user accounts and their activation state."""
    account_query = User.query
    if not current_user.is_super_admin:
        account_query = account_query.filter_by(role="user")
    accounts = account_query.order_by(User.created_at.desc(), User.id.desc()).all()
    active_admin_count = User.query.filter_by(role="admin", is_active=True).count()
    csrf_token = session.get("account_management_csrf")
    if not csrf_token:
        csrf_token = secrets.token_urlsafe(32)
        session["account_management_csrf"] = csrf_token
    return render_template(
        "admin/users.html",
        accounts=accounts,
        active_admin_count=active_admin_count,
        csrf_token=csrf_token,
    )


@bp.route("/users/<int:user_id>/deactivate", methods=["POST"])
def deactivate_user(user_id):
    """Deactivate an account without deleting its records or history."""
    _require_account_csrf()
    target = db.session.get(User, user_id)
    if target is None:
        abort(404)
    if target.role != "user" and not current_user.is_super_admin:
        abort(403)

    if target.id == current_user.id:
        flash("You cannot deactivate your own administrator account.", "danger")
        return redirect(url_for("admin.users"))

    if not target.is_active:
        flash("This account is already deactivated.", "info")
        return redirect(url_for("admin.users"))

    if target.role == "admin":
        active_admin_count = User.query.filter_by(
            role="admin", is_active=True
        ).count()
        if active_admin_count <= 1:
            flash(
                "The last active administrator account cannot be deactivated.",
                "danger",
            )
            return redirect(url_for("admin.users"))
    if target.role == "super_admin":
        active_super_admin_count = User.query.filter_by(
            role="super_admin", is_active=True
        ).count()
        if active_super_admin_count <= 1:
            flash(
                "The last active Super Administrator account cannot be deactivated.",
                "danger",
            )
            return redirect(url_for("admin.users"))

    try:
        target.deactivate()
        event = AuditEvent(
            actor_id=current_user.id,
            event_type="account_deactivated",
            entity_type="User",
            entity_id=str(target.id),
        )
        event.set_details(
            {
                "target_user_id": target.id,
                "target_email": target.email,
                "target_role": target.role,
                "target_full_name": target.full_name,
                "previous_is_active": True,
                "new_is_active": False,
                "deactivated_at": target.deactivated_at.isoformat(),
            }
        )
        db.session.add(event)
        db.session.commit()
        flash(f"Account for {target.full_name} has been deactivated.", "success")
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to deactivate user account %s", target.id)
        flash("The account could not be deactivated. No changes were saved.", "danger")

    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/reactivate", methods=["POST"])
def reactivate_user(user_id):
    """Reactivate an account while preserving all retained historical records."""
    _require_account_csrf()
    target = db.session.get(User, user_id)
    if target is None:
        abort(404)
    if target.role != "user" and not current_user.is_super_admin:
        abort(403)

    if target.is_active:
        flash("This account is already active.", "info")
        return redirect(url_for("admin.users"))

    try:
        target.reactivate()
        event = AuditEvent(
            actor_id=current_user.id,
            event_type="account_reactivated",
            entity_type="User",
            entity_id=str(target.id),
        )
        event.set_details(
            {
                "target_user_id": target.id,
                "target_email": target.email,
                "target_role": target.role,
                "target_full_name": target.full_name,
                "previous_is_active": False,
                "new_is_active": True,
                "reactivated_by": current_user.id,
            }
        )
        db.session.add(event)
        db.session.commit()
        flash(f"Account for {target.full_name} has been reactivated.", "success")
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to reactivate user account %s", target.id)
        flash("The account could not be reactivated. No changes were saved.", "danger")

    return redirect(url_for("admin.users"))


@bp.route("/regulations", methods=["GET"])
def regulations():
    """List regulatory documents, including archived historical versions."""
    regs = (
        Document.query.filter_by(filetype="regulation")
        .order_by(Document.created_at.desc())
        .all()
    )
    return render_template("admin/regulations.html", regulations=regs)


@bp.route("/regulations/upload", methods=["POST"])
def upload_regulation():
    """Upload and index a regulatory reference document."""
    if "document" not in request.files:
        flash("Payload lacks standard compliance document files.", "danger")
        return redirect(url_for("admin.regulations"))

    file = request.files["document"]
    framework = request.form.get("framework")

    if file.filename == "":
        flash("Please upload a valid statutory reference document.", "danger")
        return redirect(url_for("admin.regulations"))

    if not framework:
        flash(
            "You must explicitly assign a regulatory statute framework classification.",
            "danger",
        )
        return redirect(url_for("admin.regulations"))

    if not DocumentParser.allowed_file(file.filename):
        flash(
            "Unsupported legal file format. Please upload PDF or DOCX documents only.",
            "danger",
        )
        return redirect(url_for("admin.regulations"))

    filename = secure_filename(file.filename)
    upload_path = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_path, exist_ok=True)
    filepath = os.path.join(upload_path, f"statute_{framework}_{filename}")

    try:
        file.save(filepath)
        doc_record = Document(
            user_id=None,
            filename=filename,
            filepath=filepath,
            filetype="regulation",
            framework=framework,
            status="pending",
        )
        db.session.add(doc_record)
        db.session.commit()

        raw_text = DocumentParser.extract_text(filepath)
        doc_record.parsed_text = raw_text
        chunks = DocumentParser.chunk_text(
            raw_text, chunk_size=1200, chunk_overlap=250
        )
        if chunks:
            VectorStoreManager().add_document_chunks(
                document_id=doc_record.id,
                chunks=chunks,
                filetype="regulation",
                framework=framework,
                filename=filename,
            )

        doc_record.status = "processed"
        db.session.commit()
        flash(
            f"Regulatory file '{filename}' was parsed and indexed for {framework}.",
            "success",
        )
    except Exception as exc:
        db.session.rollback()
        print(f"[AdminUpload] Regulatory indexing failed: {exc}")
        flash(f"Ingestion failed: {exc}", "danger")

    return redirect(url_for("admin.regulations"))


@bp.route("/regulations/delete/<int:doc_id>", methods=["POST"])
def delete_regulation(doc_id):
    """Compatibility endpoint that archives a regulation without purging history."""
    doc = Document.query.filter_by(
        id=doc_id, filetype="regulation"
    ).first_or_404()

    if doc.status == "archived":
        flash("This regulatory document is already archived.", "info")
        return redirect(url_for("admin.regulations"))

    try:
        VectorStoreManager().archive_document_records(doc.id)
        doc.status = "archived"

        event = AuditEvent(
            actor_id=current_user.id,
            event_type="regulatory_document_archived",
            entity_type="Document",
            entity_id=str(doc.id),
        )
        event.set_details(
            {
                "filename": doc.filename,
                "framework": doc.framework,
                "content_sha256": doc.content_sha256,
            }
        )
        db.session.add(event)
        db.session.commit()

        flash(
            "Regulatory document archived. The source file and historical "
            "record have been retained and excluded from active retrieval.",
            "success",
        )
    except Exception as exc:
        db.session.rollback()
        flash(f"Unable to archive regulatory document: {exc}", "danger")

    return redirect(url_for("admin.regulations"))
