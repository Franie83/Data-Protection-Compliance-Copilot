from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file, current_app
from flask_login import login_required, current_user
from app import db
from app.models import Document, Analysis
from app.services.gap_analyzer import GapAnalyzer
from app.services.pdf_generator import PDFGenerator

bp = Blueprint('analysis', __name__, url_prefix='/analysis')
analyzer = GapAnalyzer()

@bp.route('/', methods=['GET'])
@login_required
def form():
    """Renders the analysis dispatch panel where policies and legal frameworks are mapped."""
    # Load processed policy documents owned by this user
    user_docs = Document.query.filter_by(
        user_id=current_user.id,
        filetype='policy',
        status='processed'
    ).order_by(Document.created_at.desc()).all()
    
    # Load completed audits
    analyses = Analysis.query.filter_by(user_id=current_user.id).order_by(Analysis.created_at.desc()).all()
    
    return render_template('analysis/form.html', documents=user_docs, analyses=analyses)


@bp.route('/run', methods=['POST'])
@login_required
def run_analysis():
    """Executes compliance check on chosen document and saves structured outcome metrics."""
    doc_id = request.form.get('document_id')
    framework = request.form.get('framework') # 'edo_digital', 'ndpa_2023', 'ndpr_2019'
    
    if not doc_id or not framework:
        flash("Please select both a valid policy document and a target regulation framework.", "danger")
        return redirect(url_for('analysis.form'))

    # Retrieve and validate selected document
    doc = Document.query.filter_by(id=doc_id, user_id=current_user.id).first_or_404()
    if doc.status != 'processed' or not doc.parsed_text:
        flash("The selected document has not been fully parsed yet. Please wait.", "warning")
        return redirect(url_for('analysis.form'))

    try:
        # Create a skeleton Analysis database entry
        audit = Analysis(
            user_id=current_user.id,
            document_id=doc.id,
            framework=framework,
            status='pending'
        )
        db.session.add(audit)
        db.session.commit()

        # Run comparison models
        results = analyzer.analyze_document_gaps(
            org_text=doc.parsed_text,
            framework=framework
        )
        
        # Populate result indicators
        audit.overall_score = results.get("overall_score", 0)
        audit.set_report_json(results.get("findings", []))
        audit.status = 'completed'
        
        db.session.commit()
        flash("Compliance gap analysis successfully executed! Review your detailed findings below.", "success")
        return redirect(url_for('analysis.view_report', analysis_id=audit.id))
        
    except Exception as e:
        db.session.rollback()
        print(f"[AnalysisService] comparative audit error: {str(e)}")
        flash(f"Audit analysis halted: {str(e)}", "danger")
        return redirect(url_for('analysis.form'))


@bp.route('/report/<int:analysis_id>', methods=['GET'])
@login_required
def view_report(analysis_id):
    """Retrieves and displays a detailed interactive compliance scorecard overview."""
    audit = Analysis.query.filter_by(id=analysis_id, user_id=current_user.id).first_or_404()
    return render_template('analysis/report.html', analysis=audit)


@bp.route('/export/<int:analysis_id>', methods=['GET'])
@login_required
def export_pdf(analysis_id):
    """Draws and downloads a printable, professional PDF audit report using ReportLab."""
    audit = Analysis.query.filter_by(id=analysis_id, user_id=current_user.id).first_or_404()
    
    if audit.status != 'completed':
        flash("Only completed compliance audits can be printed to PDF assets.", "warning")
        return redirect(url_for('analysis.view_report', analysis_id=audit.id))

    try:
        # Generate raw PDF byte array
        pdf_buffer = PDFGenerator.generate_audit_pdf(
            organization=current_user.organization_name or current_user.full_name,
            document_name=audit.document.filename,
            framework_name=audit.framework,
            compliance_score=audit.overall_score,
            findings=audit.report_json
        )
        
        # Safely download the resulting PDF stream
        safe_filename = f"Compliance_Audit_{audit.framework}_{datetime.now().strftime('%Y%m%d')}.pdf"
        return send_file(
            pdf_buffer,
            as_attachment=True,
            download_name=safe_filename,
            mimetype='application/pdf'
        )
        
    except Exception as e:
        print(f"[ExportPDF] Error rendering ReportLab flowables: {str(e)}")
        flash(f"System was unable to export PDF report: {str(e)}", "danger")
        return redirect(url_for('analysis.view_report', analysis_id=audit.id))


@bp.route('/delete/<int:analysis_id>', methods=['POST'])
@login_required
def delete_analysis(analysis_id):
    """Deletes compliance gap histories."""
    audit = Analysis.query.filter_by(id=analysis_id, user_id=current_user.id).first_or_404()
    try:
        db.session.delete(audit)
        db.session.commit()
        flash("Historical audit assessment deleted.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error purging historical report: {str(e)}", "danger")
        
    return redirect(url_for('analysis.form'))
from datetime import datetime
