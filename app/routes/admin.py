import os

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    current_app,
)
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from app import db
from app.models import AuditEvent, Document
from app.services.document_parser import DocumentParser
from app.services.vector_store import VectorStoreManager

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.before_request
@login_required
def restrict_to_admins():
    """Block non-administrators from regulatory administration."""
    if not current_user.is_admin:
        abort(403)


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
