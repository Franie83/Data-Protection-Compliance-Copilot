from datetime import datetime

from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file
from flask_login import login_required, current_user

from app import db
from app.models import Analysis, AuditEvent, Document
from app.services.gap_analyzer import GapAnalyzer
from app.services.pdf_generator import PDFGenerator

bp = Blueprint("analysis", __name__, url_prefix="/analysis")
analyzer = GapAnalyzer()


@bp.route("/", methods=["GET"])
@login_required
def form():
    """Show active policy documents and non-archived assessment history."""
    user_docs = (
        Document.query.filter_by(
            user_id=current_user.id,
            filetype="policy",
            status="processed",
        )
        .order_by(Document.created_at.desc())
        .all()
    )
    analyses = (
        Analysis.query.filter_by(user_id=current_user.id)
        .filter(Analysis.status != "archived")
        .order_by(Analysis.created_at.desc())
        .all()
    )
    return render_template(
        "analysis/form.html", documents=user_docs, analyses=analyses
    )


@bp.route("/run", methods=["POST"])
@login_required
def run_analysis():
    """Execute a compliance check and save structured outcome metrics."""
    doc_id = request.form.get("document_id")
    framework = request.form.get("framework")

    if not doc_id or not framework:
        flash(
            "Please select both a valid policy document and a target regulation framework.",
            "danger",
        )
        return redirect(url_for("analysis.form"))

    doc = Document.query.filter_by(
        id=doc_id,
        user_id=current_user.id,
        filetype="policy",
        status="processed",
    ).first_or_404()
    if not doc.parsed_text:
        flash(
            "The selected document has no extracted text available. Please reprocess it.",
            "warning",
        )
        return redirect(url_for("analysis.form"))

    try:
        audit = Analysis(
            user_id=current_user.id,
            document_id=doc.id,
            framework=framework,
            status="pending",
        )
        db.session.add(audit)
        db.session.commit()

        results = analyzer.analyze_document_gaps(
            org_text=doc.parsed_text,
            framework=framework,
        )
        audit.overall_score = results.get("overall_score", 0)
        audit.set_report_json(results.get("findings", []))
        audit.status = "completed"
        db.session.commit()

        flash(
            "Compliance gap analysis successfully executed! "
            "Review your detailed findings below.",
            "success",
        )
        return redirect(url_for("analysis.view_report", analysis_id=audit.id))
    except Exception as exc:
        db.session.rollback()
        print(f"[AnalysisService] Comparative audit error: {exc}")
        flash(f"Audit analysis halted: {exc}", "danger")
        return redirect(url_for("analysis.form"))


@bp.route("/report/<int:analysis_id>", methods=["GET"])
@login_required
def view_report(analysis_id):
    """Retrieve a report, including one retained in the archive."""
    audit = Analysis.query.filter_by(
        id=analysis_id, user_id=current_user.id
    ).first_or_404()
    return render_template("analysis/report.html", analysis=audit)


@bp.route("/export/<int:analysis_id>", methods=["GET"])
@login_required
def export_pdf(analysis_id):
    """Export a retained completed report to PDF."""
    audit = Analysis.query.filter_by(
        id=analysis_id, user_id=current_user.id
    ).first_or_404()

    if audit.status not in {"completed", "archived"}:
        flash(
            "Only completed compliance audits can be exported to PDF.",
            "warning",
        )
        return redirect(url_for("analysis.view_report", analysis_id=audit.id))

    try:
        document_name = (
            audit.document.filename
            if audit.document is not None
            else "Retained evidence unavailable"
        )
        pdf_buffer = PDFGenerator.generate_audit_pdf(
            organization=current_user.organization_name or current_user.full_name,
            document_name=document_name,
            framework_name=audit.framework,
            compliance_score=audit.overall_score,
            findings=audit.report_json,
        )
        safe_filename = (
            f"Compliance_Audit_{audit.framework}_"
            f"{datetime.now().strftime('%Y%m%d')}.pdf"
        )
        return send_file(
            pdf_buffer,
            as_attachment=True,
            download_name=safe_filename,
            mimetype="application/pdf",
        )
    except Exception as exc:
        print(f"[ExportPDF] Error rendering ReportLab flowables: {exc}")
        flash(f"System was unable to export PDF report: {exc}", "danger")
        return redirect(url_for("analysis.view_report", analysis_id=audit.id))


@bp.route("/delete/<int:analysis_id>", methods=["POST"])
@login_required
def delete_analysis(analysis_id):
    """Compatibility endpoint that archives, rather than deletes, an assessment."""
    audit = Analysis.query.filter_by(
        id=analysis_id, user_id=current_user.id
    ).first_or_404()

    if audit.status == "archived":
        flash("This assessment is already archived.", "info")
        return redirect(url_for("analysis.form"))

    try:
        previous_status = audit.status
        audit.status = "archived"

        event = AuditEvent(
            actor_id=current_user.id,
            event_type="legacy_analysis_archived",
            entity_type="Analysis",
            entity_id=str(audit.id),
        )
        event.set_details(
            {
                "previous_status": previous_status,
                "framework": audit.framework,
                "overall_score": audit.overall_score,
                "document_id": audit.document_id,
            }
        )
        db.session.add(event)
        db.session.commit()

        flash(
            "Assessment archived. Its findings and report history remain available.",
            "success",
        )
    except Exception as exc:
        db.session.rollback()
        flash(f"Unable to archive historical report: {exc}", "danger")

    return redirect(url_for("analysis.form"))
