from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db
import json

class User(db.Model, UserMixin):
    """System accounts for company privacy officers or administration teams."""
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    organization_name = db.Column(db.String(100), nullable=True)
    role = db.Column(db.String(20), default='user', nullable=False)  # 'admin' or 'user'
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationships
    documents = db.relationship('Document', backref='owner', lazy=True, cascade="all, delete-orphan")
    analyses = db.relationship('Analysis', backref='user', lazy=True, cascade="all, delete-orphan")
    conversations = db.relationship('Conversation', backref='user', lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        """Hashes the user-specified password securely."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Verifies supplied credentials against the database hash."""
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self):
        """Checks if the account holds administrator keys."""
        return self.role == 'admin'


class Document(db.Model):
    """Ingested asset files representing either internal policies or raw government regulations."""
    __tablename__ = 'documents'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=True) # None for global/admin regulations
    filename = db.Column(db.String(255), nullable=False)
    filepath = db.Column(db.String(512), nullable=False)
    filetype = db.Column(db.String(50), nullable=False, default='policy')  # 'policy' (user upload) or 'regulation' (admin system doc)
    framework = db.Column(db.String(50), nullable=True)  # 'edo_digital', 'ndpa_2023', 'ndpr_2019'
    parsed_text = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(50), default='pending')  # 'pending', 'processed', 'failed'
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationship links
    analyses = db.relationship('Analysis', backref='document', lazy=True, cascade="all, delete-orphan")


class Analysis(db.Model):
    """Structured compliance review audit results compared against local rules."""
    __tablename__ = 'analyses'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False)
    framework = db.Column(db.String(50), nullable=False)  # 'edo_digital', 'ndpa_2023', 'ndpr_2019'
    status = db.Column(db.String(50), default='pending')  # 'pending', 'completed', 'failed'
    overall_score = db.Column(db.Integer, default=0)       # 0% to 100% compliance estimate
    
    # Detailed findings stored as structured metadata string
    report_data = db.Column(db.Text, nullable=True) 
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    @property
    def report_json(self):
        """Helper to safely parse local serialized findings into JSON array list format."""
        if not self.report_data:
            return []
        try:
            return json.loads(self.report_data)
        except Exception:
            return []

    def set_report_json(self, data_list):
        """Serializes lists of findings constraints blocks into raw text strings."""
        self.report_data = json.dumps(data_list)


class Conversation(db.Model):
    """Dedicated interactive context instances keeping compliance conversations bounded."""
    __tablename__ = 'conversations'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    topic = db.Column(db.String(200), nullable=False, default="Policy Q&As")
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationships
    messages = db.relationship('ChatMessage', backref='conversation', lazy=True, cascade="all, delete-orphan")


class ChatMessage(db.Model):
    """Messages exchanged during automated policy gap consultation reviews."""
    __tablename__ = 'chat_messages'
    
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False)
    sender = db.Column(db.String(20), nullable=False)  # 'user' or 'assistant'
    text = db.Column(db.Text, nullable=False)
    citations_data = db.Column(db.Text, nullable=True) # Serialized citations
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    @property
    def citations(self):
        """Parses active document context and citation items."""
        if not self.citations_data:
            return []
        try:
            return json.loads(self.citations_data)
        except Exception:
            return []

    def set_citations(self, citations_list):
        """Stores reference regulations source identifiers as serialized list arrays."""
        self.citations_data = json.dumps(citations_list)
