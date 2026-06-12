from flask import Blueprint, render_template, request, jsonify, flash, redirect, url_for
from flask_login import login_required, current_user
from app import db
from app.models import Conversation, ChatMessage
from app.services.rag_engine import RAGEngine

bp = Blueprint('chat', __name__, url_prefix='/chat')
rag_engine = RAGEngine()

@bp.route('/', methods=['GET'])
@bp.route('/<int:conv_id>', methods=['GET'])
@login_required
def index(conv_id=None):
    """Retrieves list of user conversation logs and renders primary RAG interface panels."""
    # List all active threads owned by this user
    user_conversations = Conversation.query.filter_by(user_id=current_user.id).order_by(Conversation.created_at.desc()).all()
    
    selected_conv = None
    messages = []
    
    if conv_id:
        selected_conv = Conversation.query.filter_by(id=conv_id, user_id=current_user.id).first_or_404()
        messages = ChatMessage.query.filter_by(conversation_id=selected_conv.id).order_by(ChatMessage.created_at.asc()).all()
    elif user_conversations:
        # Auto-redirect to latest thread to resume consultations seamlessly
        return redirect(url_for('chat.index', conv_id=user_conversations[0].id))
        
    return render_template(
        'chat/index.html',
        conversations=user_conversations,
        selected_conversation=selected_conv,
        messages=messages
    )


@bp.route('/new', methods=['POST'])
@login_required
def create_conversation():
    """Initializes a new legal consultation thread."""
    topic = request.form.get('topic', 'General Compliance Consultation').strip()
    if not topic:
        topic = "General Compliance Consultation"

    try:
        new_conv = Conversation(
            user_id=current_user.id,
            topic=topic
        )
        db.session.add(new_conv)
        db.session.commit()
        return redirect(url_for('chat.index', conv_id=new_conv.id))
    except Exception as e:
        db.session.rollback()
        flash(f"Failed to start new Chat thread: {str(e)}", "danger")
        return redirect(url_for('chat.index'))


@bp.route('/message/<int:conv_id>', methods=['POST'])
@login_required
def send_message(conv_id):
    """Processes incoming messages using HTMX and returns formatted responses."""
    conv = Conversation.query.filter_by(id=conv_id, user_id=current_user.id).first_or_404()
    user_text = request.form.get('message', '').strip()
    framework = request.form.get('framework', '') # Can filter RAG results by specific statutes

    if not user_text:
        return "", 204 # Empty response

    try:
        # 1. Log user query in local SQL
        user_msg = ChatMessage(
            conversation_id=conv.id,
            sender='user',
            text=user_text
        )
        db.session.add(user_msg)
        db.session.commit()

        # 2. Extract relative conversation history
        historical_records = ChatMessage.query.filter_by(conversation_id=conv.id).order_by(ChatMessage.created_at.asc()).all()
        history_tuples = []
        # Exclude current query from history tuples to prevent duplicates inside LLM context
        for msg in historical_records[:-1]:
            if msg.sender == 'user':
                history_tuples.append((msg.text, ""))
            else:
                # Merge assistant answers with last tuple
                if history_tuples:
                    history_tuples[-1] = (history_tuples[-1][0], msg.text)

        # 3. Query RAG Synthesis Module
        rag_output = rag_engine.answer_compliance_query(
            query=user_text,
            framework=framework if framework else None,
            history=history_tuples
        )

        # 4. Save Assistant cited response
        ai_msg = ChatMessage(
            conversation_id=conv.id,
            sender='assistant',
            text=rag_output["answer"]
        )
        ai_msg.set_citations(rag_output["citations"])
        db.session.add(ai_msg)
        
        # Update thread title contextually to match initial user question
        if len(historical_records) <= 2:
            clipped_topic = user_text[:30] + "..." if len(user_text) > 30 else user_text
            conv.topic = clipped_topic
            
        db.session.commit()

        # Render message bubble items back to HTMX elements (renders just the partial message blocks)
        return render_template(
            'chat/_messages_list.html',
            user_msg=user_msg,
            ai_msg=ai_msg
        )

    except Exception as e:
        db.session.rollback()
        print(f"[ChatRoutes] Error processing query response: {str(e)}")
        # Render a structured error card fragment
        return f'<div class="p-3 bg-red-50 text-red-700 rounded-lg">Error processing message segment: {str(e)}</div>'


@bp.route('/delete/<int:conv_id>', methods=['POST'])
@login_required
def delete_conversation(conv_id):
    """Closes and deletes historical conversation logs."""
    conv = Conversation.query.filter_by(id=conv_id, user_id=current_user.id).first_or_404()
    try:
        db.session.delete(conv)
        db.session.commit()
        flash("Consultation thread permanently archived.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Error purging thread logs: {str(e)}", "danger")
        
    return redirect(url_for('chat.index'))
