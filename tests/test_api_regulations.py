import os
import tempfile
import unittest

from app import create_app, db
from app.models import (
    AuditEvent,
    RegulatoryChecklistVersion,
    RegulatorySourceVersion,
    User,
)


class RegulatoryApiTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app("testing")
        self.app.config["REGULATIONS_FOLDER"] = self.temp_dir.name
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()

        self.admin = User(
            email="admin-reg@dpcc.test",
            full_name="Regulatory Admin",
            role="admin",
        )
        self.admin.set_password("SecurePassword2026")
        self.member = User(
            email="member-reg@dpcc.test",
            full_name="Regular Member",
            role="user",
        )
        self.member.set_password("SecurePassword2026")
        db.session.add_all([self.admin, self.member])
        db.session.commit()
        self.token = None

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()
        self.temp_dir.cleanup()

    def sign_in(self, email="admin-reg@dpcc.test"):
        token = self.client.get("/api/auth/session").get_json()["csrf_token"]
        response = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(response.status_code, 200)
        self.token = response.get_json()["csrf_token"]

    def headers(self):
        return {"X-CSRF-Token": self.token}

    def upload_source(
        self,
        version_label="2025.1",
        content="Section 1\n\nControllers must protect personal data.",
        instrument_key="ndpa_2023",
    ):
        return self.client.post(
            "/api/admin/regulations",
            json={
                "instrument_key": instrument_key,
                "version_label": version_label,
                "filename": f"{instrument_key}-{version_label}.pdf",
                "content": content,
            },
            headers=self.headers(),
        )

    def compare_and_approve(self, source_id):
        compared = self.client.post(
            f"/api/admin/regulations/{source_id}/compare",
            headers=self.headers(),
        )
        self.assertEqual(compared.status_code, 201, compared.get_json())
        proposal_id = compared.get_json()["proposal"]["id"]

        revised = self.client.post(
            f"/api/admin/regulations/checklists/{proposal_id}/revise",
            json={"items": [{
                "criterion_id": "PRIV-001",
                "title": "Lawful and transparent processing",
                "requirement": "Document the applicable lawful basis and provide clear information to data subjects.",
                "legal_reference": "Administrator-verified source reference",
                "policy_type": "both",
                "risk_level": "high",
                "weight": 10,
            }]},
            headers=self.headers(),
        )
        self.assertEqual(revised.status_code, 200, revised.get_json())

        source_review = self.client.post(
            f"/api/admin/regulations/{source_id}/review",
            json={"decision": "approve", "notes": "Source checked against the official publication."},
            headers=self.headers(),
        )
        self.assertEqual(source_review.status_code, 200, source_review.get_json())

        checklist_review = self.client.post(
            f"/api/admin/regulations/checklists/{proposal_id}/review",
            json={"decision": "approve", "notes": "Proposal reviewed for controlled activation."},
            headers=self.headers(),
        )
        self.assertEqual(checklist_review.status_code, 200, checklist_review.get_json())
        return proposal_id

    def test_anonymous_user_cannot_list_regulations(self):
        self.assertEqual(self.client.get("/api/regulations").status_code, 401)

    def test_non_admin_cannot_upload_regulatory_source(self):
        self.sign_in("member-reg@dpcc.test")
        response = self.upload_source()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(RegulatorySourceVersion.query.count(), 0)

    def test_regulatory_upload_requires_csrf(self):
        self.sign_in()
        response = self.client.post(
            "/api/admin/regulations",
            json={
                "instrument_key": "ndpa_2023",
                "version_label": "2025.1",
                "filename": "ndpa.pdf",
                "content": "Section 1",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(RegulatorySourceVersion.query.count(), 0)

    def test_upload_creates_pending_immutable_source_without_activation(self):
        self.sign_in()
        response = self.upload_source()
        self.assertEqual(response.status_code, 201, response.get_json())
        payload = response.get_json()["source"]
        source = db.session.get(RegulatorySourceVersion, payload["id"])
        self.assertEqual(source.status, "pending_review")
        self.assertEqual(source.instrument_key, "ndpa_2023")
        self.assertEqual(source.version_label, "2025.1")
        self.assertTrue(source.extracted_text)
        self.assertTrue(os.path.isfile(os.path.join(self.temp_dir.name, source.storage_key)))
        self.assertIsNone(source.activated_at)
        self.assertEqual(AuditEvent.query.filter_by(event_type="regulatory_source_uploaded").count(), 1)

    def test_only_ndpa_and_gaid_are_accepted(self):
        self.sign_in()
        response = self.upload_source(instrument_key="ndpr_2019")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(RegulatorySourceVersion.query.count(), 0)

    def test_blank_regulatory_source_is_rejected(self):
        self.sign_in()
        response = self.upload_source(content="   ")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(RegulatorySourceVersion.query.count(), 0)

    def test_duplicate_source_hash_is_rejected(self):
        self.sign_in()
        first = self.upload_source(version_label="v1")
        self.assertEqual(first.status_code, 201)
        second = self.upload_source(version_label="v2")
        self.assertEqual(second.status_code, 409)
        self.assertEqual(RegulatorySourceVersion.query.count(), 1)

    def test_comparison_is_stored_as_review_only_proposal(self):
        self.sign_in()
        first = self.upload_source(
            version_label="v1",
            content="Section 1\n\nControllers must protect personal data.",
        )
        self.assertEqual(first.status_code, 201)
        source_id = first.get_json()["source"]["id"]

        response = self.client.post(
            f"/api/admin/regulations/{source_id}/compare",
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        proposal = response.get_json()["proposal"]
        self.assertEqual(proposal["status"], "proposed")
        self.assertEqual(proposal["generated_by"], "deterministic_diff")
        self.assertTrue(proposal["proposal"])
        self.assertIn("not legal interpretation", response.get_json()["notice"])
        self.assertEqual(RegulatoryChecklistVersion.query.count(), 1)


    def test_extracted_text_diff_cannot_be_approved_as_an_assessment_checklist(self):
        self.sign_in()
        uploaded = self.upload_source()
        source_id = uploaded.get_json()["source"]["id"]
        compared = self.client.post(
            f"/api/admin/regulations/{source_id}/compare",
            headers=self.headers(),
        )
        proposal_id = compared.get_json()["proposal"]["id"]
        response = self.client.post(
            f"/api/admin/regulations/checklists/{proposal_id}/review",
            json={"decision": "approve"},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            db.session.get(RegulatoryChecklistVersion, proposal_id).status,
            "proposed",
        )

    def test_checklist_revision_requires_source_reference_and_valid_weights(self):
        self.sign_in()
        uploaded = self.upload_source()
        source_id = uploaded.get_json()["source"]["id"]
        compared = self.client.post(
            f"/api/admin/regulations/{source_id}/compare",
            headers=self.headers(),
        )
        proposal_id = compared.get_json()["proposal"]["id"]
        response = self.client.post(
            f"/api/admin/regulations/checklists/{proposal_id}/revise",
            json={"items": [{
                "criterion_id": "BAD-001",
                "title": "Missing legal reference",
                "requirement": "A clear requirement.",
                "legal_reference": "",
                "policy_type": "both",
                "risk_level": "high",
                "weight": 10,
            }]},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            db.session.get(RegulatoryChecklistVersion, proposal_id).generated_by,
            "deterministic_diff",
        )

    def test_source_cannot_activate_without_source_and_checklist_approval(self):
        self.sign_in()
        uploaded = self.upload_source()
        source_id = uploaded.get_json()["source"]["id"]
        self.client.post(
            f"/api/admin/regulations/{source_id}/compare",
            headers=self.headers(),
        )

        response = self.client.post(
            f"/api/admin/regulations/{source_id}/activate",
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(db.session.get(RegulatorySourceVersion, source_id).status, "pending_review")

    def test_rejecting_source_requires_a_reason(self):
        self.sign_in()
        uploaded = self.upload_source()
        source_id = uploaded.get_json()["source"]["id"]
        response = self.client.post(
            f"/api/admin/regulations/{source_id}/review",
            json={"decision": "reject", "notes": ""},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(db.session.get(RegulatorySourceVersion, source_id).status, "pending_review")

    def test_approved_source_and_checklist_can_be_activated_explicitly(self):
        self.sign_in()
        uploaded = self.upload_source()
        source_id = uploaded.get_json()["source"]["id"]
        proposal_id = self.compare_and_approve(source_id)

        activated = self.client.post(
            f"/api/admin/regulations/{source_id}/activate",
            headers=self.headers(),
        )
        self.assertEqual(activated.status_code, 200, activated.get_json())
        self.assertEqual(db.session.get(RegulatorySourceVersion, source_id).status, "active")
        self.assertEqual(db.session.get(RegulatoryChecklistVersion, proposal_id).status, "active")
        self.assertIsNotNone(db.session.get(RegulatorySourceVersion, source_id).activated_at)
        self.assertEqual(AuditEvent.query.filter_by(event_type="regulatory_source_activated").count(), 1)

    def test_new_activation_supersedes_but_retains_prior_versions(self):
        self.sign_in()
        first = self.upload_source(
            version_label="v1",
            content="Section 1\n\nOriginal requirement.",
        )
        first_id = first.get_json()["source"]["id"]
        self.compare_and_approve(first_id)
        first_activation = self.client.post(
            f"/api/admin/regulations/{first_id}/activate",
            headers=self.headers(),
        )
        self.assertEqual(first_activation.status_code, 200)

        second = self.upload_source(
            version_label="v2",
            content="Section 1\n\nAmended requirement.",
        )
        self.assertEqual(second.status_code, 201, second.get_json())
        second_id = second.get_json()["source"]["id"]
        self.assertEqual(
            db.session.get(RegulatorySourceVersion, second_id).supersedes_version_id,
            first_id,
        )
        self.compare_and_approve(second_id)
        second_activation = self.client.post(
            f"/api/admin/regulations/{second_id}/activate",
            headers=self.headers(),
        )
        self.assertEqual(second_activation.status_code, 200, second_activation.get_json())

        self.assertEqual(db.session.get(RegulatorySourceVersion, first_id).status, "superseded")
        self.assertEqual(db.session.get(RegulatorySourceVersion, second_id).status, "active")
        self.assertEqual(RegulatorySourceVersion.query.count(), 2)
        self.assertEqual(RegulatoryChecklistVersion.query.filter_by(status="superseded").count(), 1)

    def test_member_sees_only_active_benchmark_and_not_admin_version_history(self):
        self.sign_in()
        uploaded = self.upload_source()
        source_id = uploaded.get_json()["source"]["id"]
        self.compare_and_approve(source_id)
        self.client.post(
            f"/api/admin/regulations/{source_id}/activate",
            headers=self.headers(),
        )

        self.client.post("/api/auth/logout", headers=self.headers())
        token = self.client.get("/api/auth/session").get_json()["csrf_token"]
        login = self.client.post(
            "/api/auth/login",
            json={"email": "member-reg@dpcc.test", "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(login.status_code, 200)

        response = self.client.get("/api/regulations")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["metadata"]["ndpa_2023"]["versionLabel"], "2025.1")
        self.assertNotIn("versions", payload)
        self.assertNotIn("checklist_versions", payload)

    def test_admin_can_list_all_retained_versions_and_checklists(self):
        self.sign_in()
        uploaded = self.upload_source()
        source_id = uploaded.get_json()["source"]["id"]
        self.client.post(
            f"/api/admin/regulations/{source_id}/compare",
            headers=self.headers(),
        )
        payload = self.client.get("/api/regulations").get_json()
        self.assertEqual(len(payload["versions"]), 1)
        self.assertEqual(len(payload["checklist_versions"]), 1)


if __name__ == "__main__":
    unittest.main()
