"""Versioned regulatory source management for NDPA 2023 and GAID 2025.

Uploaded sources and checklist proposals are retained as immutable versions.
Nothing becomes an assessment benchmark until an administrator reviews and
explicitly activates both the source and its checklist snapshot.
"""
import difflib
import hashlib
import hmac
import os
import uuid
from datetime import date, datetime, timezone

from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user
from werkzeug.utils import secure_filename

from app import db
from app.models import (
    AuditEvent,
    RegulatoryChecklistVersion,
    RegulatorySourceVersion,
)
from app.services.document_parser import DocumentParser


bp = Blueprint("regulations", __name__, url_prefix="/api")


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _admin_denial():
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401
    if not current_user.is_admin:
        return jsonify({"error": "Administrator access is required."}), 403
    return None


def _csrf_valid():
    expected = session.get("api_csrf_token", "")
    supplied = request.headers.get("X-CSRF-Token", "")
    return bool(expected and supplied and hmac.compare_digest(expected, supplied))


def _instrument_name(key):
    return current_app.config.get("REGULATIONS", {}).get(key)


def _storage_directory():
    folder = current_app.config["REGULATIONS_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    return folder


def _split_source_text(value):
    paragraphs = []
    for block in (value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n\n"):
        cleaned = "\n".join(line.strip() for line in block.splitlines() if line.strip())
        if cleaned:
            paragraphs.append(cleaned)
    if len(paragraphs) <= 1:
        paragraphs = [line.strip() for line in (value or "").splitlines() if line.strip()]
    return paragraphs


def _source_payload(source, include_text=False):
    active_checklist = RegulatoryChecklistVersion.query.filter_by(
        source_version_id=source.id, status="active"
    ).order_by(RegulatoryChecklistVersion.created_at.desc()).first()
    payload = {
        "id": source.id,
        "instrument_key": source.instrument_key,
        "instrument_name": _instrument_name(source.instrument_key),
        "version_label": source.version_label,
        "original_filename": source.original_filename,
        "sha256": source.sha256,
        "source_url": source.source_url,
        "supersedes_version_id": source.supersedes_version_id,
        "effective_from": source.effective_from.isoformat() if source.effective_from else None,
        "status": source.status,
        "uploaded_by_id": source.uploaded_by_id,
        "reviewed_by_id": source.reviewed_by_id,
        "review_notes": source.review_notes,
        "uploaded_at": source.uploaded_at.isoformat() if source.uploaded_at else None,
        "reviewed_at": source.reviewed_at.isoformat() if source.reviewed_at else None,
        "activated_at": source.activated_at.isoformat() if source.activated_at else None,
        "extracted_character_count": len(source.extracted_text or ""),
        "active_checklist_version_id": active_checklist.id if active_checklist else None,
    }
    if include_text:
        payload["extracted_text"] = source.extracted_text or ""
    return payload


def _checklist_payload(checklist):
    return {
        "id": checklist.id,
        "source_version_id": checklist.source_version_id,
        "version_label": checklist.version_label,
        "change_summary": checklist.change_summary,
        "status": checklist.status,
        "generated_by": checklist.generated_by,
        "approved_by_id": checklist.approved_by_id,
        "approved_at": checklist.approved_at.isoformat() if checklist.approved_at else None,
        "activated_at": checklist.activated_at.isoformat() if checklist.activated_at else None,
        "created_at": checklist.created_at.isoformat() if checklist.created_at else None,
        "proposal": checklist.checklist,
    }


def _audit(event_type, source, details):
    event = AuditEvent(
        actor_id=current_user.id,
        event_type=event_type,
        entity_type="RegulatorySourceVersion",
        entity_id=str(source.id),
    )
    event.set_details(details)
    db.session.add(event)


def _make_change_proposal(source, previous):
    """Create a review-only text diff; it does not interpret legal meaning."""
    new_lines = _split_source_text(source.extracted_text)
    old_lines = _split_source_text(previous.extracted_text) if previous else []
    changes = []

    if previous is None:
        for index, text in enumerate(new_lines[:500], start=1):
            changes.append({
                "change_type": "initial_source_segment",
                "previous_text": "",
                "proposed_text": text[:4000],
                "source_segment": index,
                "review_required": True,
            })
        summary = (
            "Initial source segmentation for administrator review. "
            "These extracted segments are not approved legal checklist criteria."
        )
    else:
        matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
        for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
            if tag == "equal":
                continue
            if tag == "replace":
                change_type = "amended"
            elif tag == "delete":
                change_type = "removed"
            else:
                change_type = "added"
            changes.append({
                "change_type": change_type,
                "previous_text": "\n\n".join(old_lines[old_start:old_end])[:4000],
                "proposed_text": "\n\n".join(new_lines[new_start:new_end])[:4000],
                "previous_segments": [old_start + 1, old_end],
                "proposed_segments": [new_start + 1, new_end],
                "review_required": True,
            })
            if len(changes) >= 500:
                break
        summary = (
            f"Deterministic text comparison against source version "
            f"{previous.version_label}: {len(changes)} changed segment group(s). "
            "The comparison identifies text changes only and does not determine "
            "their legal effect or create assessment-ready controls."
        )

    suffix = f"diff-{source.version_label}"
    label = suffix[:80]
    existing = RegulatoryChecklistVersion.query.filter_by(
        source_version_id=source.id, version_label=label
    ).first()
    if existing and existing.status != "rejected":
        return existing
    if existing and existing.status == "rejected":
        sequence = 2
        while RegulatoryChecklistVersion.query.filter_by(
            source_version_id=source.id,
            version_label=f"{label[:72]}-{sequence}",
        ).first():
            sequence += 1
        label = f"{label[:72]}-{sequence}"

    proposal = RegulatoryChecklistVersion(
        source_version_id=source.id,
        version_label=label,
        change_summary=summary,
        status="proposed",
        generated_by="deterministic_diff",
    )
    proposal.set_checklist(changes)
    db.session.add(proposal)
    return proposal


@bp.get("/regulations")
def api_list_regulations():
    """Return active regulatory references and, for admins, retained versions."""
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401

    active_sources = {}
    for key in current_app.config.get("REGULATIONS", {}):
        source = RegulatorySourceVersion.query.filter_by(
            instrument_key=key, status="active"
        ).order_by(RegulatorySourceVersion.activated_at.desc()).first()
        if source:
            active_sources[key] = source

    database = {}
    metadata = {}
    for key, title in current_app.config.get("REGULATIONS", {}).items():
        source = active_sources.get(key)
        database[key] = _split_source_text(source.extracted_text) if source else []
        metadata[key] = {
            "filename": source.original_filename if source else "",
            "uploadedAt": source.activated_at.isoformat() if source and source.activated_at else "",
            "clauseCount": len(database[key]),
            "versionLabel": source.version_label if source else None,
            "status": source.status if source else "not_configured",
            "instrumentName": title,
        }

    payload = {
        "database": database,
        "metadata": metadata,
        "active_versions": {
            key: _source_payload(source) for key, source in active_sources.items()
        },
    }
    if current_user.is_admin:
        sources = RegulatorySourceVersion.query.order_by(
            RegulatorySourceVersion.uploaded_at.desc(),
            RegulatorySourceVersion.id.desc(),
        ).all()
        checklists = RegulatoryChecklistVersion.query.order_by(
            RegulatoryChecklistVersion.created_at.desc(),
            RegulatoryChecklistVersion.id.desc(),
        ).all()
        payload["versions"] = [_source_payload(item) for item in sources]
        payload["checklist_versions"] = [_checklist_payload(item) for item in checklists]
    return jsonify(payload)


@bp.post("/admin/regulations")
def api_upload_regulatory_source():
    """Upload a new immutable source version; never activate it automatically."""
    denied = _admin_denial()
    if denied:
        return denied
    if not _csrf_valid():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    uploaded = request.files.get("file")
    data = request.form if uploaded else request.get_json(silent=True)
    if data is None:
        data = {}

    instrument_key = str(data.get("instrument_key", "")).strip().lower()
    version_label = str(data.get("version_label", "")).strip()
    if not _instrument_name(instrument_key):
        return jsonify({"error": "Instrument must be ndpa_2023 or gaid_2025."}), 400
    if not version_label or len(version_label) > 80:
        return jsonify({"error": "A version label of 1 to 80 characters is required."}), 400

    if RegulatorySourceVersion.query.filter_by(
        instrument_key=instrument_key, version_label=version_label
    ).first():
        return jsonify({"error": "That version label already exists for this instrument."}), 409

    storage_path = None
    try:
        if uploaded:
            filename = secure_filename(uploaded.filename or "")
            if not filename or not DocumentParser.allowed_file(filename):
                return jsonify({"error": "Upload a supported PDF, DOCX, XLSX, XLS or CSV source."}), 400
            extension = os.path.splitext(filename)[1].lower()
            storage_key = f"{uuid.uuid4().hex}{extension}"
            storage_path = os.path.join(_storage_directory(), storage_key)
            uploaded.save(storage_path)
            extracted_text = DocumentParser.extract_text(storage_path)
            with open(storage_path, "rb") as stream:
                digest = hashlib.sha256(stream.read()).hexdigest()
        else:
            filename = secure_filename(str(data.get("filename", "")))
            content = data.get("content", "")
            if not filename or not isinstance(content, str):
                return jsonify({"error": "Provide a supported filename and text content, or upload a file."}), 400
            if not DocumentParser.allowed_file(filename):
                return jsonify({"error": "Use a PDF, DOCX, XLSX, XLS or CSV filename."}), 400
            extracted_text = content.strip()
            if not extracted_text:
                return jsonify({"error": "A regulatory source cannot be blank."}), 400
            encoded = content.encode("utf-8")
            digest = hashlib.sha256(encoded).hexdigest()
            storage_key = f"{uuid.uuid4().hex}.txt"
            storage_path = os.path.join(_storage_directory(), storage_key)
            with open(storage_path, "wb") as stream:
                stream.write(encoded)

        if not extracted_text.strip():
            if storage_path and os.path.exists(storage_path):
                os.remove(storage_path)
            return jsonify({"error": "No readable text was extracted from the regulatory source."}), 400

        duplicate = RegulatorySourceVersion.query.filter_by(
            instrument_key=instrument_key, sha256=digest
        ).first()
        if duplicate:
            if storage_path and os.path.exists(storage_path):
                os.remove(storage_path)
            return jsonify({
                "error": "This exact source file has already been uploaded for this instrument.",
                "existing_version_id": duplicate.id,
            }), 409

        supersedes_id = data.get("supersedes_version_id")
        if supersedes_id in (None, ""):
            previous = RegulatorySourceVersion.query.filter_by(
                instrument_key=instrument_key, status="active"
            ).order_by(RegulatorySourceVersion.activated_at.desc()).first()
            if previous is None:
                previous = RegulatorySourceVersion.query.filter_by(
                    instrument_key=instrument_key
                ).order_by(RegulatorySourceVersion.uploaded_at.desc()).first()
        else:
            try:
                previous = db.session.get(RegulatorySourceVersion, int(supersedes_id))
            except (TypeError, ValueError):
                previous = None
            if previous is None or previous.instrument_key != instrument_key:
                if storage_path and os.path.exists(storage_path):
                    os.remove(storage_path)
                return jsonify({"error": "The superseded version must belong to the same instrument."}), 400

        effective_value = data.get("effective_from")
        effective_date = None
        if effective_value:
            try:
                effective_date = date.fromisoformat(str(effective_value))
            except ValueError:
                if storage_path and os.path.exists(storage_path):
                    os.remove(storage_path)
                return jsonify({"error": "effective_from must use YYYY-MM-DD."}), 400

        source = RegulatorySourceVersion(
            instrument_key=instrument_key,
            version_label=version_label,
            original_filename=filename,
            storage_key=storage_key,
            sha256=digest,
            source_url=(str(data.get("source_url", "")).strip() or None),
            supersedes_version_id=previous.id if previous else None,
            effective_from=effective_date,
            extracted_text=extracted_text,
            status="pending_review",
            uploaded_by_id=current_user.id,
        )
        if source.source_url and len(source.source_url) > 1000:
            if storage_path and os.path.exists(storage_path):
                os.remove(storage_path)
            return jsonify({"error": "source_url must not exceed 1000 characters."}), 400

        db.session.add(source)
        db.session.flush()
        _audit("regulatory_source_uploaded", source, {
            "instrument_key": instrument_key,
            "version_label": version_label,
            "filename": filename,
            "sha256": digest,
            "supersedes_version_id": source.supersedes_version_id,
            "extracted_character_count": len(extracted_text),
        })
        db.session.commit()
        return jsonify({"source": _source_payload(source, include_text=True)}), 201
    except Exception:
        db.session.rollback()
        if storage_path and os.path.exists(storage_path):
            os.remove(storage_path)
        current_app.logger.exception("Unable to persist regulatory source version")
        return jsonify({"error": "The regulatory source could not be saved. No database changes were retained."}), 500


@bp.post("/admin/regulations/<int:source_id>/compare")
def api_compare_regulatory_source(source_id):
    """Create a retained, review-only comparison proposal for a source version."""
    denied = _admin_denial()
    if denied:
        return denied
    if not _csrf_valid():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    source = db.session.get(RegulatorySourceVersion, source_id)
    if source is None:
        return jsonify({"error": "Regulatory source version not found."}), 404
    if source.status in {"active", "superseded", "rejected"}:
        return jsonify({"error": "Only a pending source version can be compared for review."}), 409

    previous = db.session.get(RegulatorySourceVersion, source.supersedes_version_id) if source.supersedes_version_id else None
    try:
        proposal = _make_change_proposal(source, previous)
        db.session.flush()
        _audit("regulatory_source_compared", source, {
            "previous_version_id": previous.id if previous else None,
            "proposal_id": proposal.id,
            "change_count": len(proposal.checklist),
            "proposal_kind": "deterministic_text_diff",
        })
        db.session.commit()
        return jsonify({
            "source": _source_payload(source),
            "proposal": _checklist_payload(proposal),
            "notice": "This is a text comparison only. It is not legal interpretation or an approved assessment checklist.",
        }), 201
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to compare regulatory source %s", source_id)
        return jsonify({"error": "The regulatory source comparison failed."}), 500


@bp.post("/admin/regulations/<int:source_id>/review")
def api_review_regulatory_source(source_id):
    """Record an explicit administrator decision on an uploaded source."""
    denied = _admin_denial()
    if denied:
        return denied
    if not _csrf_valid():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    source = db.session.get(RegulatorySourceVersion, source_id)
    if source is None:
        return jsonify({"error": "Regulatory source version not found."}), 404
    data = request.get_json(silent=True) or {}
    decision = data.get("decision")
    notes = str(data.get("notes", "")).strip()
    if decision not in {"approve", "reject"}:
        return jsonify({"error": "Decision must be approve or reject."}), 400
    if source.status not in {"pending_review", "approved"}:
        return jsonify({"error": "Only pending sources can be reviewed."}), 409
    if decision == "reject" and not notes:
        return jsonify({"error": "A reason is required when rejecting a source."}), 400

    source.status = "approved" if decision == "approve" else "rejected"
    source.reviewed_by_id = current_user.id
    source.reviewed_at = _now()
    source.review_notes = notes or None
    _audit("regulatory_source_reviewed", source, {
        "decision": decision,
        "review_notes": notes,
    })
    db.session.commit()
    return jsonify({"source": _source_payload(source)})


def _validate_checklist_items(items):
    if not isinstance(items, list) or not items or len(items) > 500:
        return "Provide between 1 and 500 assessment checklist criteria."
    allowed_policy_types = {
        "external_privacy_policy",
        "internal_data_protection_policy",
        "both",
    }
    allowed_risks = {"high", "medium", "low"}
    seen_ids = set()
    for item in items:
        if not isinstance(item, dict):
            return "Every checklist criterion must be an object."
        criterion_id = str(item.get("criterion_id", "")).strip()
        title = str(item.get("title", "")).strip()
        requirement = str(item.get("requirement", "")).strip()
        legal_reference = str(item.get("legal_reference", "")).strip()
        policy_type = item.get("policy_type")
        risk_level = str(item.get("risk_level", "")).strip().lower()
        weight = item.get("weight")
        if not criterion_id or len(criterion_id) > 80 or criterion_id in seen_ids:
            return "Each criterion needs a unique identifier of at most 80 characters."
        if not title or len(title) > 200:
            return "Each criterion needs a title of at most 200 characters."
        if not requirement or len(requirement) > 4000:
            return "Each criterion needs a requirement of at most 4000 characters."
        if not legal_reference or len(legal_reference) > 250:
            return "Each criterion needs a source-grounded legal reference of at most 250 characters."
        if policy_type not in allowed_policy_types:
            return "policy_type must be external_privacy_policy, internal_data_protection_policy, or both."
        if risk_level not in allowed_risks:
            return "risk_level must be high, medium, or low."
        if isinstance(weight, bool) or not isinstance(weight, int) or not 1 <= weight <= 100:
            return "Each criterion weight must be an integer from 1 to 100."
        seen_ids.add(criterion_id)
    return None


@bp.post("/admin/regulations/checklists/<int:checklist_id>/revise")
def api_revise_regulatory_checklist(checklist_id):
    """Convert extracted change segments into explicit, traceable assessment criteria."""
    denied = _admin_denial()
    if denied:
        return denied
    if not _csrf_valid():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    checklist = db.session.get(RegulatoryChecklistVersion, checklist_id)
    if checklist is None:
        return jsonify({"error": "Checklist proposal not found."}), 404
    if checklist.status != "proposed":
        return jsonify({"error": "Only proposed checklist versions can be revised."}), 409

    data = request.get_json(silent=True) or {}
    items = data.get("items")
    validation_error = _validate_checklist_items(items)
    if validation_error:
        return jsonify({"error": validation_error}), 400

    checklist.set_checklist(items)
    checklist.generated_by = "admin_reviewed"
    checklist.change_summary = (
        f"{checklist.change_summary or ''}\n"
        "Assessment criteria were authored/revised by an administrator and require a separate approval decision."
    ).strip()
    source = checklist.source_version
    _audit("regulatory_checklist_revised", source, {
        "checklist_version_id": checklist.id,
        "criterion_count": len(items),
        "generated_by": checklist.generated_by,
    })
    db.session.commit()
    return jsonify({"checklist": _checklist_payload(checklist)})


@bp.post("/admin/regulations/checklists/<int:checklist_id>/review")
def api_review_regulatory_checklist(checklist_id):
    """Approve or reject a proposed checklist snapshot without activating it."""
    denied = _admin_denial()
    if denied:
        return denied
    if not _csrf_valid():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    checklist = db.session.get(RegulatoryChecklistVersion, checklist_id)
    if checklist is None:
        return jsonify({"error": "Checklist proposal not found."}), 404
    data = request.get_json(silent=True) or {}
    decision = data.get("decision")
    notes = str(data.get("notes", "")).strip()
    if decision not in {"approve", "reject"}:
        return jsonify({"error": "Decision must be approve or reject."}), 400
    if checklist.status != "proposed":
        return jsonify({"error": "Only proposed checklist versions can be reviewed."}), 409
    if decision == "approve" and checklist.generated_by != "admin_reviewed":
        return jsonify({
            "error": "Extracted text differences are not assessment criteria. Revise the proposal into source-grounded checklist criteria before approval."
        }), 409
    if decision == "reject" and not notes:
        return jsonify({"error": "A reason is required when rejecting a checklist proposal."}), 400

    checklist.status = "approved" if decision == "approve" else "rejected"
    checklist.approved_by_id = current_user.id if decision == "approve" else None
    checklist.approved_at = _now() if decision == "approve" else None
    checklist.change_summary = (
        f"{checklist.change_summary or ''}\nAdministrator review: {notes}".strip()
        if notes else checklist.change_summary
    )
    source = checklist.source_version
    _audit("regulatory_checklist_reviewed", source, {
        "checklist_version_id": checklist.id,
        "decision": decision,
        "review_notes": notes,
    })
    db.session.commit()
    return jsonify({"checklist": _checklist_payload(checklist)})


@bp.post("/admin/regulations/<int:source_id>/activate")
def api_activate_regulatory_source(source_id):
    """Activate only a source and checklist that have both been explicitly approved."""
    denied = _admin_denial()
    if denied:
        return denied
    if not _csrf_valid():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400

    source = db.session.get(RegulatorySourceVersion, source_id)
    if source is None:
        return jsonify({"error": "Regulatory source version not found."}), 404
    if source.status != "approved":
        return jsonify({"error": "The regulatory source must be approved before activation."}), 409

    checklist = RegulatoryChecklistVersion.query.filter_by(
        source_version_id=source.id, status="approved"
    ).order_by(RegulatoryChecklistVersion.created_at.desc()).first()
    if checklist is None:
        return jsonify({"error": "An approved checklist proposal is required before activation."}), 409

    try:
        prior_active = RegulatorySourceVersion.query.filter_by(
            instrument_key=source.instrument_key, status="active"
        ).all()
        for prior in prior_active:
            prior.status = "superseded"
            for prior_checklist in RegulatoryChecklistVersion.query.filter_by(
                source_version_id=prior.id, status="active"
            ).all():
                prior_checklist.status = "superseded"

        source.status = "active"
        source.activated_at = _now()
        checklist.status = "active"
        checklist.activated_at = _now()
        _audit("regulatory_source_activated", source, {
            "instrument_key": source.instrument_key,
            "version_label": source.version_label,
            "checklist_version_id": checklist.id,
            "superseded_source_ids": [item.id for item in prior_active],
        })
        db.session.commit()
        return jsonify({
            "source": _source_payload(source),
            "checklist": _checklist_payload(checklist),
            "message": "The reviewed regulatory source and checklist are now active for new assessments.",
        })
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unable to activate regulatory source %s", source_id)
        return jsonify({"error": "Activation failed. The previous active version was retained."}), 500
