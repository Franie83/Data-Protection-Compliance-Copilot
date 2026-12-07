import unittest

from app import create_app, db
from app.models import (
    AssessmentPolicyEvidence,
    ComplianceAssessment,
    Organization,
    PaymentTransaction,
    RegulatoryChecklistVersion,
    RegulatorySourceVersion,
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


if __name__ == "__main__":
    unittest.main()
