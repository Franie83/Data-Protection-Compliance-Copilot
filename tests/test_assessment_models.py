import unittest

from app import create_app, db
from app.models import (
    AssessmentPolicyEvidence,
    ComplianceAssessment,
    Organization,
    PaymentTransaction,
    RegulatoryChecklistVersion,
    RegulatorySourceVersion,
    PaystackWebhookEvent,
    User,
)


class AssessmentModelTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def test_organisation_can_be_assessed_without_either_policy(self):
        organization = Organization(legal_name="Example Organisation")
        user = User(
            email="officer@example.test",
            full_name="Test Officer",
            organization=organization,
            role="user",
        )
        user.set_password("test-password")
        db.session.add_all([organization, user])
        db.session.flush()

        ndpa = RegulatorySourceVersion(
            instrument_key="ndpa_2023",
            version_label="2023",
            original_filename="ndpa.pdf",
            storage_key="regulations/ndpa/ndpa.pdf",
            sha256="a" * 64,
            status="active",
        )
        gaid = RegulatorySourceVersion(
            instrument_key="gaid_2025",
            version_label="2025",
            original_filename="gaid.pdf",
            storage_key="regulations/gaid/gaid.pdf",
            sha256="b" * 64,
            status="active",
        )
        db.session.add_all([ndpa, gaid])
        db.session.flush()

        checklist = RegulatoryChecklistVersion(
            source_version=gaid,
            version_label="initial",
            checklist_data="[]",
            status="active",
        )
        payment = PaymentTransaction(
            organization=organization,
            user=user,
            reference="test-reference",
            amount_minor=100,
            currency="NGN",
            package_code="test-package",
            status="verified",
        )
        db.session.add_all([checklist, payment])
        db.session.flush()

        assessment = ComplianceAssessment(
            organization=organization,
            requested_by=user,
            payment=payment,
            ndpa_source_version=ndpa,
            gaid_source_version=gaid,
            checklist_version=checklist,
            status="in_progress",
            external_policy_score=0,
            internal_policy_score=0,
        )
        db.session.add(assessment)
        db.session.flush()

        db.session.add_all(
            [
                AssessmentPolicyEvidence(
                    assessment=assessment,
                    policy_type="external_privacy_policy",
                    is_missing=True,
                    score=0,
                ),
                AssessmentPolicyEvidence(
                    assessment=assessment,
                    policy_type="internal_data_protection_policy",
                    is_missing=True,
                    score=0,
                ),
            ]
        )
        db.session.commit()

        self.assertEqual(len(assessment.policy_evidence), 2)
        self.assertTrue(all(item.is_missing for item in assessment.policy_evidence))
        self.assertTrue(all(float(item.score) == 0 for item in assessment.policy_evidence))
        self.assertIsNone(assessment.policy_evidence[0].document)
        self.assertEqual(assessment.organization.legal_name, "Example Organisation")
        self.assertEqual(assessment.payment.reference, "test-reference")
        self.assertEqual(assessment.ndpa_source_version.instrument_key, "ndpa_2023")
        self.assertEqual(assessment.gaid_source_version.instrument_key, "gaid_2025")

    def test_policy_type_is_separately_recorded(self):
        organization = Organization(legal_name="Policy Test Ltd")
        user = User(email="policy@example.test", full_name="Policy User")
        user.set_password("test-password")
        db.session.add_all([organization, user])
        db.session.flush()

        from app.models import Document

        document = Document(
            user_id=user.id,
            organization_id=organization.id,
            filename="privacy-policy.pdf",
            filepath="uploads/privacy-policy.pdf",
            filetype="policy",
            policy_type="external_privacy_policy",
            status="processed",
        )
        db.session.add(document)
        db.session.commit()

        self.assertTrue(document.is_policy)
        self.assertEqual(document.policy_type, "external_privacy_policy")


    def test_assessment_keeps_separate_ndpa_and_gaid_checklist_snapshots(self):
        organization = Organization(legal_name="Snapshot Test Ltd")
        user = User(email="snapshot@example.test", full_name="Snapshot User")
        user.set_password("test-password")
        db.session.add_all([organization, user])
        db.session.flush()

        ndpa = RegulatorySourceVersion(
            instrument_key="ndpa_2023",
            version_label="ndpa-v1",
            original_filename="ndpa.pdf",
            storage_key="regulations/ndpa/v1.pdf",
            sha256="c" * 64,
        )
        gaid = RegulatorySourceVersion(
            instrument_key="gaid_2025",
            version_label="gaid-v1",
            original_filename="gaid.pdf",
            storage_key="regulations/gaid/v1.pdf",
            sha256="d" * 64,
        )
        db.session.add_all([ndpa, gaid])
        db.session.flush()

        ndpa_checklist = RegulatoryChecklistVersion(
            source_version=ndpa,
            version_label="ndpa-checklist-v1",
            checklist_data='[{"id":"ndpa-control"}]',
            status="active",
        )
        gaid_checklist = RegulatoryChecklistVersion(
            source_version=gaid,
            version_label="gaid-checklist-v1",
            checklist_data='[{"id":"gaid-control"}]',
            status="active",
        )
        db.session.add_all([ndpa_checklist, gaid_checklist])
        db.session.flush()

        assessment = ComplianceAssessment(
            organization=organization,
            requested_by=user,
            ndpa_source_version=ndpa,
            gaid_source_version=gaid,
            ndpa_checklist_version=ndpa_checklist,
            gaid_checklist_version=gaid_checklist,
        )
        db.session.add(assessment)
        db.session.commit()

        self.assertEqual(
            assessment.ndpa_checklist_version.version_label, "ndpa-checklist-v1"
        )
        self.assertEqual(
            assessment.gaid_checklist_version.version_label, "gaid-checklist-v1"
        )

    def test_regulatory_source_can_point_to_superseded_version(self):
        previous = RegulatorySourceVersion(
            instrument_key="ndpa_2023",
            version_label="v1",
            original_filename="ndpa-v1.pdf",
            storage_key="regulations/ndpa/v1.pdf",
            sha256="e" * 64,
        )
        db.session.add(previous)
        db.session.flush()

        revised = RegulatorySourceVersion(
            instrument_key="ndpa_2023",
            version_label="v2",
            original_filename="ndpa-v2.pdf",
            storage_key="regulations/ndpa/v2.pdf",
            sha256="f" * 64,
            supersedes_version_id=previous.id,
        )
        db.session.add(revised)
        db.session.commit()
        self.assertEqual(revised.supersedes_version_id, previous.id)

    def test_paystack_webhook_event_id_is_unique(self):
        first = PaystackWebhookEvent(
            event_id="event-unique-001",
            event_type="charge.success",
            transaction_reference="dpcc-ref-001",
            payload_sha256="a" * 64,
        )
        db.session.add(first)
        db.session.commit()

        duplicate = PaystackWebhookEvent(
            event_id="event-unique-001",
            event_type="charge.success",
            transaction_reference="dpcc-ref-001",
            payload_sha256="a" * 64,
        )
        db.session.add(duplicate)
        from sqlalchemy.exc import IntegrityError
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()


if __name__ == "__main__":
    unittest.main()
