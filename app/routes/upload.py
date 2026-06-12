import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from app import db
from app.models import Document
from app.services.document_parser import DocumentParser
from app.services.vector_store import VectorStoreManager

bp = Blueprint('upload', __name__, url_prefix='/upload')

@bp.route('/', methods=['GET'])
@login_required
def index():
    """Renders the document workspace listing previously indexed corporate records."""
    # Administrators see everything, standard users see only their respective uploaded documents
    if current_user.is_admin:
        docs = Document.query.all()
    else:
        docs = Document.query.filter_by(user_id=current_user.id, filetype='policy').order_by(Document.created_at.desc()).all()
        
    return render_template('upload/index.html', documents=docs)


@bp.route('/process', methods=['POST'])
@login_required
def process_file():
    """Handles parsing and vector indexing of uploaded corporate policies."""
    if 'document' not in request.files:
        flash("No file division part found in raw query payload.", "danger")
        return redirect(url_for('upload.index'))
        
    file = request.files['document']
    if file.filename == '':
        flash("Please choose a valid local PDF or DOCX file to upload.", "danger")
        return redirect(url_for('upload.index'))

    if file and DocumentParser.allowed_file(file.filename):
        filename = secure_filename(file.filename)
        upload_path = current_app.config['UPLOAD_FOLDER']
        os.makedirs(upload_path, exist_ok=True)
        
        filepath = os.path.join(upload_path, f"user_{current_user.id}_{filename}")
        
        try:
            # Save raw file locally on disk
            file.save(filepath)
            
            # 1. Establish SQLAlchemy database index record
            doc_record = Document(
                user_id=current_user.id,
                filename=filename,
                filepath=filepath,
                filetype='policy',
                status='pending'
            )
            db.session.add(doc_record)
            db.session.commit()
            
            # 2. Extract textual components from the raw file
            raw_text = DocumentParser.extract_text(filepath)
            doc_record.parsed_text = raw_text
            
            # 3. Fragment texts into segments and load to Chroma Vector Library
            chunks = DocumentParser.chunk_text(raw_text)
            if chunks:
                v_manager = VectorStoreManager()
                # Index into vector database
                v_manager.add_document_chunks(
                    document_id=doc_record.id,
                    chunks=chunks,
                    filetype='policy',
                    filename=filename
                )
            
            # 4. Finalize database processing states
            doc_record.status = 'processed'
            db.session.commit()
            
            flash(f"Document '{filename}' successfully parsed and Indexed! Ready for AI Gap Analysis.", "success")
            
        except Exception as e:
            db.session.rollback()
            print(f"[UploadService] Critical indexing error: {str(e)}")
            flash(f"Failed to index document: {str(e)}", "danger")
            
        return redirect(url_for('upload.index'))
    else:
        # File holds illegal extension structures
        flash("Unsupported file format. Please upload PDF or DOCX documents only.", "danger")
        return redirect(url_for('upload.index'))


@bp.route('/delete/<int:doc_id>', methods=['POST'])
@login_required
def delete_document(doc_id):
    """Purges uploaded policy document records both from database schemas and Chroma registries."""
    doc = Document.query.get_or_404(doc_id)
    
    # Restrict deletions to owners and site admins
    if not current_user.is_admin and doc.user_id != current_user.id:
        flash("You are unauthorized to modify this compliance asset.", "danger")
        return redirect(url_for('upload.index'))
        
    try:
        # Purge references inside local vector store indexed structures
        try:
            v_manager = VectorStoreManager()
            v_manager.purge_document_records(doc.id)
        except Exception as e:
            print(f"[DeleteService] Vector purge safe warning: {str(e)}")

        # Delete physical asset on container disk space
        if os.path.exists(doc.filepath):
            os.remove(doc.filepath)
            
        # Delete SQL Database schema mapping
        db.session.delete(doc)
        db.session.commit()
        
        flash("Selected document successfully removed from alignment directories.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Warning: Discrepancy observed during document deletion: {str(e)}", "danger")
        
    return redirect(url_for('upload.index'))
