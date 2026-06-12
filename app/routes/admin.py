import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, current_app
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from app import db
from app.models import Document
from app.services.document_parser import DocumentParser
from app.services.vector_store import VectorStoreManager

bp = Blueprint('admin', __name__, url_prefix='/admin')

@bp.before_request
@login_required
def restrict_to_admins():
    """Safety guard blocking non-administrators from accessing backend regulatory adjustments."""
    if not current_user.is_admin:
        abort(403)  # Forbidden access


@bp.route('/regulations', methods=['GET'])
def regulations():
    """Lists indexed regulatory documents across Nigerian framework types."""
    # Find all Documents of type 'regulation'
    regs = Document.query.filter_by(filetype='regulation').order_by(Document.created_at.desc()).all()
    return render_template('admin/regulations.html', regulations=regs)


@bp.route('/regulations/upload', methods=['POST'])
def upload_regulation():
    """Uploads and embeds core governing policies (e.g. NDPA, NDPR or Edo State Digital Policies)."""
    if 'document' not in request.files:
        flash("Payload lacks standard compliance document files.", "danger")
        return redirect(url_for('admin.regulations'))
        
    file = request.files['document']
    framework = request.form.get('framework') # 'edo_digital', 'ndpa_2023', 'ndpr_2019'
    
    if file.filename == '':
        flash("Please upload a valid statutory reference text document.", "danger")
        return redirect(url_for('admin.regulations'))
        
    if not framework:
        flash("You must explicitly assign a regulatory statute framework classification.", "danger")
        return redirect(url_for('admin.regulations'))

    if file and DocumentParser.allowed_file(file.filename):
        filename = secure_filename(file.filename)
        upload_path = current_app.config['UPLOAD_FOLDER']
        os.makedirs(upload_path, exist_ok=True)
        
        filepath = os.path.join(upload_path, f"statute_{framework}_{filename}")
        
        try:
            # Save file locally on disk
            file.save(filepath)
            
            # 1. Establish SQLAlchemy database index record (associated with no user)
            doc_record = Document(
                user_id=None,
                filename=filename,
                filepath=filepath,
                filetype='regulation',
                framework=framework,
                status='pending'
            )
            db.session.add(doc_record)
            db.session.commit()
            
            # 2. Extract texts
            raw_text = DocumentParser.extract_text(filepath)
            doc_record.parsed_text = raw_text
            
            # 3. Embedding and Indexing
            chunks = DocumentParser.chunk_text(raw_text, chunk_size=1200, chunk_overlap=250)
            if chunks:
                v_manager = VectorStoreManager()
                # Embed and save segments
                v_manager.add_document_chunks(
                    document_id=doc_record.id,
                    chunks=chunks,
                    filetype='regulation',
                    framework=framework,
                    filename=filename
                )
                
            doc_record.status = 'processed'
            db.session.commit()
            
            flash(f"Statutory file '{filename}' parsed and successfully loaded into vector directories of {framework}.", "success")
            
        except Exception as e:
            db.session.rollback()
            print(f"[AdminUpload] Critical indexing of regulation failed: {str(e)}")
            flash(f"Ingestion failed: {str(e)}", "danger")
            
        return redirect(url_for('admin.regulations'))
    else:
        flash("Unsupported legal file format. Please upload PDF or DOCX documents only.", "danger")
        return redirect(url_for('admin.regulations'))


@bp.route('/regulations/delete/<int:doc_id>', methods=['POST'])
def delete_regulation(doc_id):
    """Purges core regulatory text guidelines and wipes vector database embeddings."""
    doc = Document.query.filter_by(id=doc_id, filetype='regulation').first_or_404()
    
    try:
        # Purge references inside local vector store indexed structures
        try:
            v_manager = VectorStoreManager()
            v_manager.purge_document_records(doc.id)
        except Exception as e:
            print(f"[AdminDelete] Vector purge safe warning: {str(e)}")

        # Delete physical file on disk
        if os.path.exists(doc.filepath):
            os.remove(doc.filepath)
            
        # Delete SQL Database schema mapping
        db.session.delete(doc)
        db.session.commit()
        
        flash("Official regulation guideline purged from active indices.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Warning: Discrepancy observed: {str(e)}", "danger")
        
    return redirect(url_for('admin.regulations'))
