import io
import os
import tempfile
import unittest
from unittest.mock import patch

from app import create_app, db
from app.models import AuditEvent, Document, User


class DocumentApiTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app("testing")
        self.app.config["UPLOAD_FOLDER"] = self.temp_dir.name
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        self.admin = User(email="admin@dpcc.test", full_name="Admin", role="admin")
        self.admin.set_password("SecurePassword2026")
        self.member = User(email="member@dpcc.test", full_name="Member", role="user")
        self.member.set_password("SecurePassword2026")
        self.other = User(email="other@dpcc.test", full_name="Other", role="user")
        self.other.set_password("SecurePassword2026")
        db.session.add_all([self.admin, self.member, self.other])
        db.session.commit()
        self.token = None

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()
        self.temp_dir.cleanup()

    def sign_in(self, email="member@dpcc.test"):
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

    def create_document(self, filename="privacy-policy.docx", content="Policy text"):
        return self.client.post(
            "/api/documents",
            json={"filename": filename, "content": content},
            headers=self.headers(),
        )

    def test_anonymous_user_cannot_list_documents(self):
        self.assertEqual(self.client.get("/api/documents").status_code, 401)

    def test_anonymous_user_cannot_create_document(self):
        response = self.client.post("/api/documents", json={"filename": "policy.docx", "content": "text"})
        self.assertEqual(response.status_code, 401)

    def test_document_creation_requires_csrf(self):
        self.sign_in()
        response = self.client.post("/api/documents", json={"filename": "policy.docx", "content": "text"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Document.query.count(), 0)

    def test_member_can_create_and_list_persistent_text_document(self):
        self.sign_in()
        response = self.create_document(content="  External privacy policy  ")
        self.assertEqual(response.status_code, 201)
        payload = response.get_json()
        self.assertEqual(payload["content"], "External privacy policy")
        self.assertEqual(payload["status"], "processed")
        record = db.session.get(Document, payload["id"])
        self.assertEqual(record.user_id, self.member.id)
        self.assertTrue(os.path.isfile(record.filepath))
        listed = self.client.get("/api/documents")
        self.assertEqual([item["id"] for item in listed.get_json()], [record.id])

    def test_blank_document_is_accepted_and_retained(self):
        self.sign_in()
        response = self.create_document(content="   ")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["content"], "")
        self.assertEqual(Document.query.one().parsed_text, "")

    def test_unsupported_extension_is_rejected(self):
        self.sign_in()
        response = self.create_document(filename="../unsafe.exe")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Document.query.count(), 0)

    def test_non_text_json_content_is_rejected(self):
        self.sign_in()
        response = self.client.post(
            "/api/documents",
            json={"filename": "policy.docx", "content": {"unexpected": "object"}},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 400)

    def test_member_cannot_view_or_archive_another_members_document(self):
        self.sign_in()
        document_id = self.create_document().get_json()["id"]
        self.client.post("/api/auth/logout", headers=self.headers())
        token = self.client.get("/api/auth/session").get_json()["csrf_token"]
        self.client.post(
            "/api/auth/login",
            json={"email": "other@dpcc.test", "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": token},
        )
        new_token = self.client.get("/api/auth/session").get_json()["csrf_token"]
        denied = self.client.delete(f"/api/documents/{document_id}", headers={"X-CSRF-Token": new_token})
        self.assertEqual(denied.status_code, 404)

    def test_member_can_archive_without_deleting_file_or_database_record(self):
        self.sign_in()
        document_id = self.create_document().get_json()["id"]
        record = db.session.get(Document, document_id)
        original_path = record.filepath
        with patch("app.routes.api.VectorStoreManager.archive_document_records", return_value=True):
            archived = self.client.delete(f"/api/documents/{document_id}", headers=self.headers())
        self.assertEqual(archived.status_code, 200)
        self.assertEqual(db.session.get(Document, document_id).status, "archived")
        self.assertTrue(os.path.isfile(original_path))
        self.assertEqual(AuditEvent.query.filter_by(event_type="document_archived").count(), 1)

    def test_member_cannot_archive_without_csrf(self):
        self.sign_in()
        document_id = self.create_document().get_json()["id"]
        response = self.client.delete(f"/api/documents/{document_id}")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(db.session.get(Document, document_id).status, "processed")


    def test_multipart_upload_is_parsed_and_persisted(self):
        self.sign_in()
        response = self.client.post(
            "/api/documents",
            data={
                "file": (io.BytesIO(b"Privacy policy\nPurpose limitation"), "privacy.csv"),
                "policy_type": "external_privacy_policy",
            },
            headers=self.headers(),
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 201)
        payload = response.get_json()
        self.assertIn("Purpose limitation", payload["content"])
        self.assertEqual(payload["policy_type"], "external_privacy_policy")
        record = db.session.get(Document, payload["id"])
        self.assertTrue(os.path.isfile(record.filepath))
        self.assertEqual(record.status, "processed")

    def test_archived_documents_are_hidden_from_active_workspace_list(self):
        self.sign_in()
        document_id = self.create_document().get_json()["id"]
        with patch("app.routes.api.VectorStoreManager.archive_document_records", return_value=True):
            response = self.client.delete(f"/api/documents/{document_id}", headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/documents").get_json(), [])

    def test_administrator_can_list_documents_from_all_accounts(self):
        self.sign_in()
        self.create_document()
        self.client.post("/api/auth/logout", headers=self.headers())
        token = self.client.get("/api/auth/session").get_json()["csrf_token"]
        self.client.post(
            "/api/auth/login",
            json={"email": "admin@dpcc.test", "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": token},
        )
        response = self.client.get("/api/documents")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.get_json()), 1)
