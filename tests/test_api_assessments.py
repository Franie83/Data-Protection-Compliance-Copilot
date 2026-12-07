import json
import unittest
from unittest.mock import patch

from app import create_app, db
from app.models import (
    AssessmentPolicyEvidence, AuditEvent, ComplianceAssessment, Document,
    Organization, PaymentTransaction, RegulatoryChecklistVersion,
    RegulatorySourceVersion, User,
)


class AssessmentApiTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        self.user = User(email="assess@example.test", full_name="Assessment User")
        self.user.set_password("SecurePassword2026")
        self.other = User(email="other@example.test", full_name="Other User")
        self.other.set_password("SecurePassword2026")
        self.admin = User(email="admin-assess@example.test", full_name="Admin", role="admin")
        self.admin.set_password("SecurePassword2026")
        self.organization = Organization(legal_name="Assessment Organisation")
        self.other_org = Organization(legal_name="Other Organisation")
        db.session.add_all([self.user, self.other, self.admin, self.organization, self.other_org])
        db.session.flush()
        self.user.organization_id = self.organization.id
        self.other.organization_id = self.other_org.id
        db.session.commit()
        self.token = None
        self.payment = PaymentTransaction(
            organization_id=self.organization.id, user_id=self.user.id,
            reference="assessment-paid-ref", amount_minor=10000, currency="NGN",
            package_code="test-package", status="paid",
        )
        db.session.add(self.payment)
        for key, label in (("ndpa_2023", "NDPA 2023"), ("gaid_2025", "GAID 2025")):
            source = RegulatorySourceVersion(
                instrument_key=key, version_label="v1", original_filename=f"{key}.pdf",
                storage_key=f"{key}.pdf", sha256=("a" if key == "ndpa_2023" else "b") * 64,
                status="active",
            )
            db.session.add(source)
            db.session.flush()
            checklist = RegulatoryChecklistVersion(
                source_version_id=source.id, version_label=f"{key}-controls-v1",
                status="active", checklist_data=json.dumps([{
                    "criterion_id": f"{key}-001", "title": f"{label} control",
                    "requirement": "Maintain documented safeguards for personal data.",
                    "legal_reference": "Administrator-approved source reference",
                    "policy_type": "both", "risk_level": "high", "weight": 10,
                }]),
            )
            db.session.add(checklist)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def sign_in(self, email="assess@example.test"):
        token = self.client.get("/api/auth/session").get_json()["csrf_token"]
        response = self.client.post(
            "/api/auth/login", json={"email": email, "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.token = response.get_json()["csrf_token"]

    def headers(self):
        return {"X-CSRF-Token": self.token}

    def _mock_assessment(self, policy_type, policy_text, checklists):
        controls = [
            item for key in ("ndpa_2023", "gaid_2025")
            for item in checklists[key]
            if item.get("policy_type", "both") in ("both", policy_type)
        ]
        findings = [{
            "criterion_id": item["criterion_id"], "title": item["title"],
            "instrument_key": key, "legal_reference": item["legal_reference"],
            "status": "non_compliant" if not policy_text.strip() else "compliant",
            "evidence": "Missing evidence" if not policy_text.strip() else "Policy text reviewed",
            "gap": "Policy is missing" if not policy_text.strip() else "",
            "corrective_action": "Create and implement the required control.",
            "risk_level": item.get("risk_level", "high"), "weight": float(item["weight"]),
        } for key in ("ndpa_2023", "gaid_2025") for item in checklists[key]
          if item.get("policy_type", "both") in ("both", policy_type)]
        score = 0 if not policy_text.strip() else 100
        return {"score": score, "risk_level": "high" if score == 0 else "low", "findings": findings}

    def test_anonymous_user_cannot_create_or_list_assessments(self):
        self.assertEqual(self.client.get("/api/assessments").status_code, 401)
        self.assertEqual(self.client.post("/api/assessments", json={}).status_code, 401)

    def test_assessment_requires_csrf(self):
        self.sign_in()
        response = self.client.post("/api/assessments", json={"payment_id": self.payment.id})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ComplianceAssessment.query.count(), 0)

    def test_assessment_requires_organisation_profile(self):
        self.sign_in("other@example.test")
        self.other.organization_id = None
        db.session.commit()
        response = self.client.post(
            "/api/assessments", json={"payment_id": self.payment.id}, headers=self.headers()
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn("organisation profile", response.get_json()["error"].lower())

    def test_assessment_requires_matching_verified_payment(self):
        self.sign_in()
        response = self.client.post(
            "/api/assessments", json={"payment_id": 9999}, headers=self.headers()
        )
        self.assertEqual(response.status_code, 402)
        self.assertEqual(ComplianceAssessment.query.count(), 0)

    @patch("app.routes.assessments.assess_policy")
    def test_missing_and_blank_policies_are_assessed_as_zero_and_reported(self, mocked):
        mocked.side_effect = self._mock_assessment
        blank = Document(
            user_id=self.user.id, organization_id=self.organization.id,
            filename="blank-external.pdf", filepath="blank.txt", filetype="policy",
            policy_type="external_privacy_policy", parsed_text="   ", status="processed",
        )
        db.session.add(blank)
        db.session.commit()
        self.sign_in()
        response = self.client.post(
            "/api/assessments",
            json={"payment_id": self.payment.id, "documents": {
                "external_privacy_policy": blank.id,
            }},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        assessment = ComplianceAssessment.query.one()
        self.assertEqual(float(assessment.external_policy_score), 0)
        self.assertEqual(float(assessment.internal_policy_score), 0)
        self.assertEqual(float(assessment.overall_score), 0)
        self.assertEqual(len(assessment.policy_evidence), 2)
        self.assertTrue(all(item.is_missing for item in assessment.policy_evidence))
        self.assertTrue(all(float(item.score) == 0 for item in assessment.policy_evidence))
        self.assertIsNotNone(assessment.ndpa_source_version_id)
        self.assertIsNotNone(assessment.gaid_source_version_id)
        self.assertEqual(AuditEvent.query.filter_by(event_type="compliance_assessment_completed").count(), 1)

    @patch("app.routes.assessments.assess_policy")
    def test_two_policy_types_are_scored_separately_and_overall_is_average(self, mocked):
        mocked.side_effect = self._mock_assessment
        external = Document(
            user_id=self.user.id, organization_id=self.organization.id,
            filename="external.pdf", filepath="external.txt", filetype="policy",
            policy_type="external_privacy_policy", parsed_text="Public privacy notice.",
            status="processed",
        )
        internal = Document(
            user_id=self.user.id, organization_id=self.organization.id,
            filename="internal.pdf", filepath="internal.txt", filetype="policy",
            policy_type="internal_data_protection_policy", parsed_text="Internal safeguards.",
            status="processed",
        )
        db.session.add_all([external, internal])
        db.session.commit()
        self.sign_in()
        response = self.client.post(
            "/api/assessments",
            json={"payment_id": self.payment.id, "documents": {
                "external_privacy_policy": external.id,
                "internal_data_protection_policy": internal.id,
            }},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        payload = response.get_json()["assessment"]
        self.assertEqual(payload["external_policy_score"], 100)
        self.assertEqual(payload["internal_policy_score"], 100)
        self.assertEqual(payload["overall_score"], 100)
        self.assertEqual(len(payload["policy_evidence"]), 2)

    def test_user_cannot_read_another_organisations_assessment(self):
        assessment = ComplianceAssessment(
            organization_id=self.other_org.id, requested_by_id=self.other.id,
            status="completed", overall_score=50,
        )
        db.session.add(assessment)
        db.session.commit()
        self.sign_in()
        self.assertEqual(self.client.get(f"/api/assessments/{assessment.id}").status_code, 404)

    def test_member_can_save_and_retrieve_organisation_profile(self):
        self.sign_in()
        response = self.client.post(
            "/api/organization",
            json={"legal_name": "Updated Organisation", "industry": "Technology",
                  "processing_activities": "Customer account administration"},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(db.session.get(Organization, self.organization.id).legal_name, "Updated Organisation")
        self.assertEqual(self.client.get("/api/organization").get_json()["organization"]["industry"], "Technology")

    def test_assessment_history_is_scoped_to_organisation(self):
        own = ComplianceAssessment(
            organization_id=self.organization.id, requested_by_id=self.user.id,
            status="completed", overall_score=70,
        )
        foreign = ComplianceAssessment(
            organization_id=self.other_org.id, requested_by_id=self.other.id,
            status="completed", overall_score=90,
        )
        db.session.add_all([own, foreign])
        db.session.commit()
        self.sign_in()
        response = self.client.get("/api/assessments")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.get_json()], [own.id])


if __name__ == "__main__":
    unittest.main()
