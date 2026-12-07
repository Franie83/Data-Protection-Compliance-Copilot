"""Persistent, organisation-scoped paid compliance assessment APIs."""
import hmac
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user

from app import db
from app.models import (
    AssessmentPolicyEvidence,
    AuditEvent,
    ComplianceAssessment,
    Document,
    Organization,
    PaymentTransaction,
    RegulatoryChecklistVersion,
    RegulatorySourceVersion,
)
from app.services.assessment_engine import (
    AssessmentProviderError,
    POLICY_TYPES,
    assess_policy,
)

bp = Blueprint("assessments", __name__, url_prefix="/api")


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _csrf_ok():
    expected = session.get("api_csrf_token", "")
    supplied = request.headers.get("X-CSRF-Token", "")
    return bool(expected and supplied and hmac.compare_digest(expected, supplied))


def _auth_error():
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401
    return None


def _assessment_access(assessment):
    if current_user.is_admin:
        return True
    return current_user.organization_id == assessment.organization_id


def _active_benchmarks():
    result = {}
    for key in ("ndpa_2023", "gaid_2025"):
        source = RegulatorySourceVersion.query.filter_by(
            instrument_key=key, status="active"
        ).order_by(RegulatorySourceVersion.activated_at.desc(), RegulatorySourceVersion.id.desc()).first()
        if source is None:
            return None, f"No active {key} source is configured."
        checklist = RegulatoryChecklistVersion.query.filter_by(
            source_version_id=source.id, status="active"
        ).order_by(RegulatoryChecklistVersion.activated_at.desc(), RegulatoryChecklistVersion.id.desc()).first()
        if checklist is None:
            return None, f"No active approved checklist is configured for {key}."
        result[key] = {"source": source, "checklist": checklist}
    return result, None


def _assessment_payload(assessment, include_findings=True):
    payload = {
        "id": assessment.id,
        "organization_id": assessment.organization_id,
        "organization_name": assessment.organization.legal_name,
        "status": assessment.status,
        "overall_score": float(assessment.overall_score) if assessment.overall_score is not None else None,
        "external_policy_score": float(assessment.external_policy_score),
        "internal_policy_score": float(assessment.internal_policy_score),
        "risk_level": assessment.risk_level,
        "created_at": assessment.created_at.isoformat() if assessment.created_at else None,
        "completed_at": assessment.completed_at.isoformat() if assessment.completed_at else None,
        "payment_id": assessment.payment_id,
        "regulatory_versions": {
            "ndpa_2023": {
                "source_version_id": assessment.ndpa_source_version_id,
                "checklist_version_id": assessment.ndpa_checklist_version_id,
                "version_label": assessment.ndpa_source_version.version_label if assessment.ndpa_source_version else None,
            },
            "gaid_2025": {
                "source_version_id": assessment.gaid_source_version_id,
                "checklist_version_id": assessment.gaid_checklist_version_id,
                "version_label": assessment.gaid_source_version.version_label if assessment.gaid_source_version else None,
            },
        },
    }
    if include_findings:
        payload["policy_evidence"] = [{
            "id": evidence.id,
            "policy_type": evidence.policy_type,
            "is_missing": evidence.is_missing,
            "score": float(evidence.score),
            "filename": evidence.document_filename_snapshot,
            "sha256": evidence.document_sha256_snapshot,
            "findings": evidence.findings,
        } for evidence in assessment.policy_evidence]
        payload["snapshot"] = assessment.snapshot
    return payload


@bp.get("/organization")
def get_organization_profile():
    denied = _auth_error()
    if denied:
        return denied
    organization = db.session.get(Organization, current_user.organization_id) if current_user.organization_id else None
    if not organization:
        return jsonify({"organization": None})
    return jsonify({"organization": {
        "id": organization.id,
        "legal_name": organization.legal_name,
        "registration_number": organization.registration_number,
        "industry": organization.industry,
        "website": organization.website,
        "country": organization.country,
        "state": organization.state,
        "address": organization.address,
        "contact_email": organization.contact_email,
        "contact_phone": organization.contact_phone,
        "processing_activities": organization.processing_activities,
    }})


@bp.post("/organization")
def save_organization_profile():
    denied = _auth_error()
    if denied:
        return denied
    if current_user.is_admin:
        return jsonify({"error": "Platform administrators do not own an organisation assessment profile."}), 403
    if not _csrf_ok():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON organisation profile is required."}), 400
    legal_name = str(data.get("legal_name", "")).strip()
    if not legal_name or len(legal_name) > 255:
        return jsonify({"error": "Organisation legal name is required (maximum 255 characters)."}), 400
    fields = {
        "registration_number": 100,
        "industry": 150,
        "website": 255,
        "state": 100,
        "contact_email": 255,
        "contact_phone": 50,
    }
    for field, limit in fields.items():
        value = data.get(field)
        if value is not None and (not isinstance(value, str) or len(value.strip()) > limit):
            return jsonify({"error": f"{field} must be text no longer than {limit} characters."}), 400
    organization = db.session.get(Organization, current_user.organization_id) if current_user.organization_id else None
    if organization is None:
        organization = Organization(legal_name=legal_name)
        db.session.add(organization)
        db.session.flush()
        current_user.organization_id = organization.id
    organization.legal_name = legal_name
    for field in fields:
        value = data.get(field)
        setattr(organization, field, value.strip() if isinstance(value, str) else value)
    organization.country = str(data.get("country") or "Nigeria").strip()[:100]
    organization.address = str(data.get("address") or "").strip()[:5000]
    organization.processing_activities = str(data.get("processing_activities") or "").strip()[:12000]
    current_user.organization_name = legal_name
    event = AuditEvent(
        organization_id=organization.id,
        actor_id=current_user.id,
        event_type="organization_profile_saved",
        entity_type="Organization",
        entity_id=str(organization.id),
    )
    event.set_details({"legal_name": legal_name})
    db.session.add(event)
    db.session.commit()
    return jsonify({"organization": {"id": organization.id, "legal_name": organization.legal_name}}), 200


@bp.post("/assessments")
def create_assessment():
    denied = _auth_error()
    if denied:
        return denied
    if current_user.is_admin:
        return jsonify({"error": "A platform administrator cannot submit an organisation assessment."}), 403
    if not _csrf_ok():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400
    organization = db.session.get(Organization, current_user.organization_id) if current_user.organization_id else None
    if organization is None:
        return jsonify({"error": "Complete and save your organisation profile before requesting an assessment."}), 409

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    payment_id = data.get("payment_id")
    try:
        payment_id = int(payment_id)
    except (TypeError, ValueError):
        return jsonify({"error": "A verified Paystack payment is required before assessment."}), 402
    payment = db.session.get(PaymentTransaction, payment_id)
    if (
        payment is None or payment.status != "paid"
        or payment.organization_id != organization.id
        or payment.user_id != current_user.id
        or payment.provider != "paystack"
    ):
        return jsonify({"error": "The payment is not verified for this organisation and account."}), 402
    if payment.assessment is not None:
        return jsonify({"error": "This payment has already been used for an assessment.", "assessment_id": payment.assessment.id}), 409

    benchmarks, error = _active_benchmarks()
    if error:
        return jsonify({"error": error}), 409

    documents = {}
    for policy_type in POLICY_TYPES:
        document_id = data.get("documents", {}).get(policy_type) if isinstance(data.get("documents"), dict) else None
        document = None
        if document_id not in (None, ""):
            try:
                document_id = int(document_id)
            except (TypeError, ValueError):
                return jsonify({"error": f"Invalid document reference for {policy_type}."}), 400
            document = Document.query.filter_by(
                id=document_id,
                organization_id=organization.id,
                filetype="policy",
                policy_type=policy_type,
            ).filter(Document.status != "archived").first()
            if document is None:
                return jsonify({"error": f"The selected {policy_type} document is unavailable to this organisation."}), 404
        documents[policy_type] = document

    checklists = {key: value["checklist"].checklist for key, value in benchmarks.items()}
    try:
        results = {}
        for policy_type in POLICY_TYPES:
            document = documents[policy_type]
            text = (document.parsed_text or "") if document else ""
            results[policy_type] = assess_policy(policy_type, text, checklists)

        external = results["external_privacy_policy"]
        internal = results["internal_data_protection_policy"]
        overall = round((external["score"] + internal["score"]) / 2, 2)
        risk = "low" if overall >= 85 else "medium" if overall >= 60 else "high"

        assessment = ComplianceAssessment(
            organization_id=organization.id,
            requested_by_id=current_user.id,
            payment_id=payment.id,
            ndpa_source_version_id=benchmarks["ndpa_2023"]["source"].id,
            gaid_source_version_id=benchmarks["gaid_2025"]["source"].id,
            ndpa_checklist_version_id=benchmarks["ndpa_2023"]["checklist"].id,
            gaid_checklist_version_id=benchmarks["gaid_2025"]["checklist"].id,
            status="completed",
            overall_score=overall,
            external_policy_score=external["score"],
            internal_policy_score=internal["score"],
            risk_level=risk,
            completed_at=_now(),
        )
        snapshot = {
            "scoring_method": "weighted_control_status",
            "policy_types": list(POLICY_TYPES),
            "regulatory_sources": {
                key: {
                    "source_version_id": value["source"].id,
                    "version_label": value["source"].version_label,
                    "sha256": value["source"].sha256,
                    "checklist_version_id": value["checklist"].id,
                    "checklist_version_label": value["checklist"].version_label,
                    "checklist": value["checklist"].checklist,
                } for key, value in benchmarks.items()
            },
            "organization_profile": {
                "legal_name": organization.legal_name,
                "industry": organization.industry,
                "processing_activities": organization.processing_activities,
            },
            "score_threshold": {"certificate_eligible": overall >= 85, "threshold_percent": 85},
            "notice": "This is a platform assessment, not NDPC accreditation or legal advice.",
        }
        assessment.set_snapshot(snapshot)
        db.session.add(assessment)
        db.session.flush()

        for policy_type in POLICY_TYPES:
            document = documents[policy_type]
            evidence = AssessmentPolicyEvidence(
                assessment_id=assessment.id,
                document_id=document.id if document else None,
                policy_type=policy_type,
                is_missing=not bool(document and (document.parsed_text or "").strip()),
                score=results[policy_type]["score"],
                document_filename_snapshot=document.filename if document else None,
                document_sha256_snapshot=document.content_sha256 if document else None,
            )
            evidence.set_findings(results[policy_type]["findings"])
            evidence.set_evidence_details({
                "source": "uploaded_policy" if document and (document.parsed_text or "").strip() else "missing_or_blank",
                "document_id": document.id if document else None,
            })
            db.session.add(evidence)

        event = AuditEvent(
            organization_id=organization.id,
            actor_id=current_user.id,
            event_type="compliance_assessment_completed",
            entity_type="ComplianceAssessment",
            entity_id=str(assessment.id),
        )
        event.set_details({
            "payment_id": payment.id,
            "overall_score": overall,
            "external_policy_score": external["score"],
            "internal_policy_score": internal["score"],
            "risk_level": risk,
        })
        db.session.add(event)
        db.session.commit()
        return jsonify({"assessment": _assessment_payload(assessment)}), 201
    except AssessmentProviderError as exc:
        db.session.rollback()
        current_app.logger.warning("Assessment provider unavailable or invalid: %s", exc)
        return jsonify({"error": str(exc)}), 503
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Compliance assessment failed.")
        return jsonify({"error": "The assessment could not be completed. No report was issued."}), 500


@bp.get("/assessments")
def list_assessments():
    denied = _auth_error()
    if denied:
        return denied
    query = ComplianceAssessment.query
    if not current_user.is_admin:
        if not current_user.organization_id:
            return jsonify([])
        query = query.filter_by(organization_id=current_user.organization_id)
    items = query.order_by(ComplianceAssessment.created_at.desc(), ComplianceAssessment.id.desc()).all()
    return jsonify([_assessment_payload(item, include_findings=False) for item in items])


@bp.get("/assessments/<int:assessment_id>")
def get_assessment(assessment_id):
    denied = _auth_error()
    if denied:
        return denied
    assessment = db.session.get(ComplianceAssessment, assessment_id)
    if assessment is None or not _assessment_access(assessment):
        return jsonify({"error": "Assessment not found."}), 404
    return jsonify({"assessment": _assessment_payload(assessment)})
