import json
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app import db


def _utcnow():
    """Return naive UTC for compatibility with existing DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _json_load(value, fallback):
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback


class Organization(db.Model):
    """An organisation whose data protection compliance is assessed."""

    __tablename__ = "organizations"

    id = db.Column(db.Integer, primary_key=True)
    legal_name = db.Column(db.String(255), nullable=False, index=True)
    registration_number = db.Column(db.String(100), nullable=True, index=True)
    industry = db.Column(db.String(150), nullable=True)
    website = db.Column(db.String(255), nullable=True)
    country = db.Column(db.String(100), nullable=False, default="Nigeria")
    state = db.Column(db.String(100), nullable=True)
    address = db.Column(db.Text, nullable=True)
    contact_email = db.Column(db.String(255), nullable=True)
    contact_phone = db.Column(db.String(50), nullable=True)
    processing_activities = db.Column(db.Text, nullable=True)
    profile_data = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )

    users = db.relationship("User", back_populates="organization", lazy=True)
    documents = db.relationship("Document", back_populates="organization", lazy=True)
    assessments = db.relationship("ComplianceAssessment", back_populates="organization", lazy=True)

    @property
    def profile(self):
        return _json_load(self.profile_data, {})

    def set_profile(self, value):
        self.profile_data = json.dumps(value or {})


class User(db.Model, UserMixin):
    """System accounts for organisation users and platform administrators."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(100), nullable=False)
    organization_name = db.Column(db.String(100), nullable=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    role = db.Column(db.String(20), default="user", nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)
    deactivated_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    organization = db.relationship("Organization", back_populates="users")
    # Retained records must never be deleted as a side effect of account removal.
    # RESTRICT foreign keys plus passive_deletes leave the database to reject
    # destructive user deletion; routine account closure uses deactivation.
    documents = db.relationship(
        "Document", backref="owner", lazy=True, passive_deletes="all"
    )
    analyses = db.relationship(
        "Analysis", backref="user", lazy=True, passive_deletes="all"
    )
    conversations = db.relationship(
        "Conversation", backref="user", lazy=True, passive_deletes="all"
    )
    initiated_payments = db.relationship("PaymentTransaction", back_populates="user", lazy=True)
    audit_events = db.relationship("AuditEvent", back_populates="actor", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def deactivate(self):
        """Disable sign-in while preserving all account-linked records."""
        # SQLAlchemy column defaults are applied at INSERT time, so a new
        # unsaved User may still have is_active=None here. Always assign False
        # explicitly to ensure pre-persistence deactivation is retained.
        self.is_active = False
        if self.deactivated_at is None:
            self.deactivated_at = _utcnow()

    def reactivate(self):
        """Restore sign-in without changing retained historical records."""
        self.is_active = True
        self.deactivated_at = None

    @property
    def is_admin(self):
        """Return whether the account has operational or platform admin access."""
        return self.role in {"admin", "super_admin"}

    @property
    def is_super_admin(self):
        """Return whether the account has platform-wide super administrator access."""
        return self.role == "super_admin"

    @property
    def profile_organization_name(self):
        return self.organization.legal_name if self.organization else self.organization_name


class Document(db.Model):
    """Uploaded organisation policy or retained regulatory source document."""

    __tablename__ = "documents"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True,
        index=True
    )
    filename = db.Column(db.String(255), nullable=False)
    filepath = db.Column(db.String(512), nullable=False)
    filetype = db.Column(db.String(50), nullable=False, default="policy")
    policy_type = db.Column(db.String(40), nullable=True, index=True)
    framework = db.Column(db.String(50), nullable=True)
    parsed_text = db.Column(db.Text, nullable=True)
    content_sha256 = db.Column(db.String(64), nullable=True, index=True)
    status = db.Column(db.String(50), default="pending")
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    organization = db.relationship("Organization", back_populates="documents")
    # Deleting a source document must not delete historical analysis reports.
    analyses = db.relationship(
        "Analysis", backref="document", lazy=True, passive_deletes="all"
    )
    external_policy_evidence = db.relationship(
        "AssessmentPolicyEvidence", back_populates="document", lazy=True
    )

    @property
    def is_policy(self):
        return self.filetype == "policy" and self.policy_type in {
            "external_privacy_policy", "internal_data_protection_policy"
        }


class Analysis(db.Model):
    """Legacy report record retained while the new assessment workflow is introduced."""

    __tablename__ = "analyses"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    # Nullable so a future migrated legacy analysis can represent a no-policy assessment.
    document_id = db.Column(
        db.Integer, db.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    framework = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(50), default="pending")
    overall_score = db.Column(db.Integer, default=0)
    report_data = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    @property
    def report_json(self):
        return _json_load(self.report_data, [])

    def set_report_json(self, data_list):
        self.report_data = json.dumps(data_list)


class Conversation(db.Model):
    """Dedicated interactive context instances keeping compliance conversations bounded."""

    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    topic = db.Column(db.String(200), nullable=False, default="Policy Q&As")
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    # Consultation messages are retained; deleting a conversation with messages
    # is rejected by the database rather than cascading into the message history.
    messages = db.relationship(
        "ChatMessage", backref="conversation", lazy=True, passive_deletes="all"
    )


class ChatMessage(db.Model):
    """Messages exchanged during automated policy gap consultation reviews."""

    __tablename__ = "chat_messages"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("conversations.id", ondelete="RESTRICT"), nullable=False
    )
    sender = db.Column(db.String(20), nullable=False)
    text = db.Column(db.Text, nullable=False)
    citations_data = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    @property
    def citations(self):
        return _json_load(self.citations_data, [])

    def set_citations(self, citations_list):
        self.citations_data = json.dumps(citations_list)


class RegulatorySourceVersion(db.Model):
    """Immutable uploaded version of an NDPA or GAID regulatory source."""

    __tablename__ = "regulatory_source_versions"
    __table_args__ = (
        db.UniqueConstraint("instrument_key", "version_label", name="uq_reg_source_instrument_version"),
    )

    id = db.Column(db.Integer, primary_key=True)
    instrument_key = db.Column(db.String(40), nullable=False, index=True)
    version_label = db.Column(db.String(80), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    storage_key = db.Column(db.String(700), nullable=False)
    sha256 = db.Column(db.String(64), nullable=False, index=True)
    source_url = db.Column(db.String(1000), nullable=True)
    supersedes_version_id = db.Column(
        db.Integer, db.ForeignKey("regulatory_source_versions.id"), nullable=True
    )
    effective_from = db.Column(db.Date, nullable=True)
    extracted_text = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="uploaded", index=True)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    review_notes = db.Column(db.Text, nullable=True)
    uploaded_at = db.Column(db.DateTime, default=_utcnow, nullable=False)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    activated_at = db.Column(db.DateTime, nullable=True)

    uploaded_by = db.relationship("User", foreign_keys=[uploaded_by_id])
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])
    checklist_versions = db.relationship(
        "RegulatoryChecklistVersion", back_populates="source_version", lazy=True
    )


class RegulatoryChecklistVersion(db.Model):
    """AI-proposed or admin-approved immutable checklist snapshot."""

    __tablename__ = "regulatory_checklist_versions"
    __table_args__ = (
        db.UniqueConstraint("source_version_id", "version_label", name="uq_checklist_source_version"),
    )

    id = db.Column(db.Integer, primary_key=True)
    source_version_id = db.Column(
        db.Integer, db.ForeignKey("regulatory_source_versions.id"), nullable=False
    )
    version_label = db.Column(db.String(80), nullable=False)
    checklist_data = db.Column(db.Text, nullable=False)
    change_summary = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="proposed", index=True)
    generated_by = db.Column(db.String(30), nullable=False, default="system")
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)
    activated_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    source_version = db.relationship("RegulatorySourceVersion", back_populates="checklist_versions")
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])

    @property
    def checklist(self):
        return _json_load(self.checklist_data, [])

    def set_checklist(self, value):
        self.checklist_data = json.dumps(value or [])


class ComplianceAssessment(db.Model):
    """Paid or otherwise authorised organisation assessment with frozen source snapshots."""

    __tablename__ = "compliance_assessments"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    requested_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    payment_id = db.Column(db.Integer, db.ForeignKey("payment_transactions.id"), nullable=True)
    ndpa_source_version_id = db.Column(
        db.Integer, db.ForeignKey("regulatory_source_versions.id"), nullable=True
    )
    gaid_source_version_id = db.Column(
        db.Integer, db.ForeignKey("regulatory_source_versions.id"), nullable=True
    )
    # Separate frozen checklist references prevent NDPA and GAID snapshots
    # from being conflated. checklist_version_id remains for legacy records.
    checklist_version_id = db.Column(
        db.Integer, db.ForeignKey("regulatory_checklist_versions.id"), nullable=True
    )
    ndpa_checklist_version_id = db.Column(
        db.Integer, db.ForeignKey("regulatory_checklist_versions.id"), nullable=True
    )
    gaid_checklist_version_id = db.Column(
        db.Integer, db.ForeignKey("regulatory_checklist_versions.id"), nullable=True
    )
    status = db.Column(db.String(30), nullable=False, default="draft", index=True)
    overall_score = db.Column(db.Numeric(5, 2), nullable=True)
    external_policy_score = db.Column(db.Numeric(5, 2), nullable=False, default=0)
    internal_policy_score = db.Column(db.Numeric(5, 2), nullable=False, default=0)
    risk_level = db.Column(db.String(20), nullable=True)
    assessment_snapshot = db.Column(db.Text, nullable=True)
    report_storage_key = db.Column(db.String(700), nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    organization = db.relationship("Organization", back_populates="assessments")
    requested_by = db.relationship("User", foreign_keys=[requested_by_id])
    payment = db.relationship("PaymentTransaction", foreign_keys=[payment_id], back_populates="assessment")
    ndpa_source_version = db.relationship(
        "RegulatorySourceVersion", foreign_keys=[ndpa_source_version_id]
    )
    gaid_source_version = db.relationship(
        "RegulatorySourceVersion", foreign_keys=[gaid_source_version_id]
    )
    checklist_version = db.relationship(
        "RegulatoryChecklistVersion", foreign_keys=[checklist_version_id]
    )
    ndpa_checklist_version = db.relationship(
        "RegulatoryChecklistVersion", foreign_keys=[ndpa_checklist_version_id]
    )
    gaid_checklist_version = db.relationship(
        "RegulatoryChecklistVersion", foreign_keys=[gaid_checklist_version_id]
    )
    policy_evidence = db.relationship(
        "AssessmentPolicyEvidence", back_populates="assessment", lazy=True,
        cascade="all, delete-orphan"
    )
    certificate = db.relationship(
        "ComplianceCertificate", back_populates="assessment", uselist=False
    )

    @property
    def snapshot(self):
        return _json_load(self.assessment_snapshot, {})

    def set_snapshot(self, value):
        self.assessment_snapshot = json.dumps(value or {})


class AssessmentPolicyEvidence(db.Model):
    """Evidence and result for one of the two separately assessed policy types."""

    __tablename__ = "assessment_policy_evidence"
    __table_args__ = (
        db.UniqueConstraint("assessment_id", "policy_type", name="uq_assessment_policy_type"),
    )

    id = db.Column(db.Integer, primary_key=True)
    assessment_id = db.Column(
        db.Integer, db.ForeignKey("compliance_assessments.id", ondelete="CASCADE"),
        nullable=False
    )
    document_id = db.Column(
        db.Integer, db.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    policy_type = db.Column(db.String(40), nullable=False)
    is_missing = db.Column(db.Boolean, nullable=False, default=True)
    score = db.Column(db.Numeric(5, 2), nullable=False, default=0)
    findings_data = db.Column(db.Text, nullable=True)
    document_filename_snapshot = db.Column(db.String(255), nullable=True)
    document_sha256_snapshot = db.Column(db.String(64), nullable=True)
    evidence_storage_key = db.Column(db.String(700), nullable=True)
    evidence_metadata = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    assessment = db.relationship("ComplianceAssessment", back_populates="policy_evidence")
    document = db.relationship("Document", back_populates="external_policy_evidence")

    @property
    def findings(self):
        return _json_load(self.findings_data, [])

    def set_findings(self, value):
        self.findings_data = json.dumps(value or [])

    @property
    def evidence_details(self):
        return _json_load(self.evidence_metadata, {})

    def set_evidence_details(self, value):
        self.evidence_metadata = json.dumps(value or {})


class PaymentTransaction(db.Model):
    """Server-verified Paystack transaction record; amounts are stored in minor units."""

    __tablename__ = "payment_transactions"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    provider = db.Column(db.String(30), nullable=False, default="paystack")
    reference = db.Column(db.String(120), unique=True, nullable=False, index=True)
    amount_minor = db.Column(db.BigInteger, nullable=False)
    currency = db.Column(db.String(3), nullable=False)
    package_code = db.Column(db.String(80), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="initialized", index=True)
    provider_transaction_id = db.Column(db.String(120), nullable=True)
    verification_data = db.Column(db.Text, nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )

    organization = db.relationship("Organization")
    user = db.relationship("User", back_populates="initiated_payments")
    assessment = db.relationship("ComplianceAssessment", back_populates="payment", uselist=False)

    @property
    def verification(self):
        return _json_load(self.verification_data, {})

    def set_verification(self, value):
        self.verification_data = json.dumps(value or {})


class ComplianceCertificate(db.Model):
    """Platform-issued certificate history; not an NDPC accreditation."""

    __tablename__ = "compliance_certificates"

    id = db.Column(db.Integer, primary_key=True)
    assessment_id = db.Column(
        db.Integer, db.ForeignKey("compliance_assessments.id"), nullable=False, unique=True
    )
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    certificate_number = db.Column(db.String(100), unique=True, nullable=False, index=True)
    score_at_issue = db.Column(db.Numeric(5, 2), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="issued", index=True)
    issued_at = db.Column(db.DateTime, default=_utcnow, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=True)
    revoked_at = db.Column(db.DateTime, nullable=True)
    revocation_reason = db.Column(db.Text, nullable=True)
    certificate_storage_key = db.Column(db.String(700), nullable=True)

    assessment = db.relationship("ComplianceAssessment", back_populates="certificate")
    organization = db.relationship("Organization")


class AuditEvent(db.Model):
    """Append-oriented audit trail for sensitive administrative and assessment actions."""

    __tablename__ = "audit_events"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=True, index=True
    )
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    event_type = db.Column(db.String(100), nullable=False, index=True)
    entity_type = db.Column(db.String(80), nullable=True)
    entity_id = db.Column(db.String(100), nullable=True)
    details_data = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)

    actor = db.relationship("User", back_populates="audit_events")
    organization = db.relationship("Organization")

    @property
    def details(self):
        return _json_load(self.details_data, {})

    def set_details(self, value):
        self.details_data = json.dumps(value or {})


class PaystackWebhookEvent(db.Model):
    """Idempotency ledger for verified Paystack webhook deliveries."""

    __tablename__ = "paystack_webhook_events"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.String(160), unique=True, nullable=False, index=True)
    event_type = db.Column(db.String(100), nullable=False)
    transaction_reference = db.Column(db.String(120), nullable=True, index=True)
    payload_sha256 = db.Column(db.String(64), nullable=False)
    processing_status = db.Column(db.String(30), nullable=False, default="received", index=True)
    received_at = db.Column(db.DateTime, default=_utcnow, nullable=False)
    processed_at = db.Column(db.DateTime, nullable=True)
    failure_reason = db.Column(db.Text, nullable=True)
