import os

from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, abort
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from app import db
from app.models import AuditEvent, Document
from app.services.document_parser import DocumentParser
from app.services.vector_store import VectorStoreManager

bp = Blueprint("upload", __name__, url_prefix="/upload")


@bp.route("/", methods=["GET"])
@login_required
def index():
    """Renders active indexed documents; archived evidence remains retained."""
    query = Document.query
    if current_user.is_admin:
        docs = query.order_by(Document.created_at.desc()).all()
    else:
        docs = (
            query.filter_by(user_id=current_user.id, filetype="policy")
            .order_by(Document.created_at.desc())
            .all()
        )

    return render_template("upload/index.html", documents=docs)


@bp.route("/process", methods=["POST"])
@login_required
def process_file():
    """Handles parsing and vector indexing of uploaded corporate policies."""
    if "document" not in request.files:
        flash("No file division part found in raw query payload.", "danger")
        return redirect(url_for("upload.index"))

    file = request.files["document"]
    if file.filename == "":
        flash("Please choose a valid local PDF or DOCX file to upload.", "danger")
        return redirect(url_for("upload.index"))

    if file and DocumentParser.allowed_file(file.filename):
        filename = secure_filename(file.filename)
        upload_path = current_app.config["UPLOAD_FOLDER"]
        os.makedirs(upload_path, exist_ok=True)

        filepath = os.path.join(
            upload_path, f"user_{current_user.id}_{filename}"
        )

        try:
            file.save(filepath)
            doc_record = Document(
                user_id=current_user.id,
                filename=filename,
                filepath=filepath,
                filetype="policy",
                status="pending",
            )
            db.session.add(doc_record)
            db.session.commit()

            raw_text = DocumentParser.extract_text(filepath)
            doc_record.parsed_text = raw_text
            chunks = DocumentParser.chunk_text(raw_text)
            if chunks:
                VectorStoreManager().add_document_chunks(
                    document_id=doc_record.id,
                    chunks=chunks,
                    filetype="policy",
                    filename=filename,
                )

            doc_record.status = "processed"
            db.session.commit()
            flash(
                f"Document '{filename}' successfully parsed and indexed! "
                "Ready for AI Gap Analysis.",
                "success",
            )
        except Exception as exc:
            db.session.rollback()
            print(f"[UploadService] Critical indexing error: {exc}")
            flash(f"Failed to index document: {exc}", "danger")

        return redirect(url_for("upload.index"))

    flash(
        "Unsupported file format. Please upload PDF or DOCX documents only.",
        "danger",
    )
    return redirect(url_for("upload.index"))


@bp.route("/delete/<int:doc_id>", methods=["POST"])
@login_required
def delete_document(doc_id):
    """Compatibility endpoint that archives evidence without deleting it."""
    doc = db.session.get(Document, doc_id)
    if doc is None:
        abort(404)

    if not current_user.is_admin and doc.user_id != current_user.id:
        flash("You are unauthorized to modify this compliance asset.", "danger")
        return redirect(url_for("upload.index"))

    if doc.status == "archived":
        flash("This document is already archived.", "info")
        return redirect(url_for("upload.index"))

    try:
        # Update the vector metadata first. If this fails, keep the SQL record
        # active so the document and search index cannot silently diverge.
        VectorStoreManager().archive_document_records(doc.id)
        doc.status = "archived"

        event = AuditEvent(
            organization_id=doc.organization_id,
            actor_id=current_user.id,
            event_type="document_archived",
            entity_type="Document",
            entity_id=str(doc.id),
        )
        event.set_details(
            {
                "filename": doc.filename,
                "filetype": doc.filetype,
                "content_sha256": doc.content_sha256,
            }
        )
        db.session.add(event)
        db.session.commit()

        flash(
            "Document archived. Its original file, database record and "
            "assessment references have been retained.",
            "success",
        )
    except Exception as exc:
        db.session.rollback()
        flash(f"Unable to archive document: {exc}", "danger")

    return redirect(url_for("upload.index"))
