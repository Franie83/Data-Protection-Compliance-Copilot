import os
import tempfile
import unittest
from unittest.mock import patch

from app import create_app, db
from app.models import (
    Analysis,
    AuditEvent,
    ChatMessage,
    Conversation,
    Document,
    User,
)


class RetentionRouteTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        self.temp_paths = []

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()
        for path in self.temp_paths:
            if os.path.exists(path):
                os.remove(path)

    def make_user(self, role="user"):
        user = User(
            email=f"{role}-{len(self.temp_paths)}-{id(self)}@example.test",
            full_name=f"Retention {role.title()}",
            role=role,
        )
        user.set_password("retention-test-password")
        db.session.add(user)
        db.session.commit()
        return user

    def login(self, user):
        response = self.client.post(
            "/auth/login",
            data={
                "email": user.email,
                "password": "retention-test-password",
            },
        )
        self.assertEqual(response.status_code, 302)

    def make_retained_file(self):
        handle = tempfile.NamedTemporaryFile(delete=False)
        handle.write(b"retained compliance evidence")
        handle.close()
        self.temp_paths.append(handle.name)
        return handle.name

    def test_policy_delete_endpoint_archives_file_and_database_record(self):
        user = self.make_user()
        filepath = self.make_retained_file()
        document = Document(
            user_id=user.id,
            filename="policy.pdf",
            filepath=filepath,
            filetype="policy",
            status="processed",
        )
        db.session.add(document)
        db.session.commit()
        document_id = document.id
        self.login(user)

        with patch(
            "app.routes.upload.VectorStoreManager.archive_document_records",
            return_value=True,
        ) as archive_vectors:
            response = self.client.post(f"/upload/delete/{document_id}")

        self.assertEqual(response.status_code, 302)
        archive_vectors.assert_called_once_with(document_id)
        self.assertTrue(os.path.exists(filepath))
        self.assertEqual(db.session.get(Document, document_id).status, "archived")
        self.assertEqual(
            AuditEvent.query.filter_by(
                event_type="document_archived",
                entity_id=str(document_id),
            ).count(),
            1,
        )

    def test_regulatory_delete_endpoint_archives_source_instead_of_purging(self):
        admin = self.make_user(role="admin")
        filepath = self.make_retained_file()
        document = Document(
            user_id=None,
            filename="ndpa.pdf",
            filepath=filepath,
            filetype="regulation",
            framework="ndpa_2023",
            status="processed",
        )
        db.session.add(document)
        db.session.commit()
        document_id = document.id
        self.login(admin)

        with patch(
            "app.routes.admin.VectorStoreManager.archive_document_records",
            return_value=True,
        ) as archive_vectors:
            response = self.client.post(
                f"/admin/regulations/delete/{document_id}"
            )

        self.assertEqual(response.status_code, 302)
        archive_vectors.assert_called_once_with(document_id)
        self.assertTrue(os.path.exists(filepath))
        self.assertEqual(db.session.get(Document, document_id).status, "archived")
        self.assertEqual(
            AuditEvent.query.filter_by(
                event_type="regulatory_document_archived",
                entity_id=str(document_id),
            ).count(),
            1,
        )

    def test_analysis_delete_endpoint_archives_report_and_keeps_findings(self):
        user = self.make_user()
        analysis = Analysis(
            user_id=user.id,
            document_id=None,
            framework="ndpa_2023",
            status="completed",
            overall_score=72,
            report_data='[{"control":"test","finding":"retained"}]',
        )
        db.session.add(analysis)
        db.session.commit()
        analysis_id = analysis.id
        self.login(user)

        response = self.client.post(f"/analysis/delete/{analysis_id}")

        self.assertEqual(response.status_code, 302)
        retained = db.session.get(Analysis, analysis_id)
        self.assertEqual(retained.status, "archived")
        self.assertEqual(retained.overall_score, 72)
        self.assertEqual(retained.report_json[0]["finding"], "retained")
        self.assertEqual(
            AuditEvent.query.filter_by(
                event_type="legacy_analysis_archived",
                entity_id=str(analysis_id),
            ).count(),
            1,
        )

    def test_conversation_delete_endpoint_does_not_delete_messages(self):
        user = self.make_user()
        conversation = Conversation(user_id=user.id, topic="Retention test")
        db.session.add(conversation)
        db.session.flush()
        message = ChatMessage(
            conversation_id=conversation.id,
            sender="user",
            text="Keep this consultation history",
        )
        db.session.add(message)
        db.session.commit()
        conversation_id = conversation.id
        message_id = message.id
        self.login(user)

        response = self.client.post(f"/chat/delete/{conversation_id}")

        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(db.session.get(Conversation, conversation_id))
        self.assertIsNotNone(db.session.get(ChatMessage, message_id))


    def test_retention_foreign_keys_restrict_account_and_conversation_deletion(self):
        """Historical ownership and chat references must not cascade on deletion."""
        expected_restrict = {
            ("documents", "user_id"),
            ("analyses", "user_id"),
            ("conversations", "user_id"),
            ("chat_messages", "conversation_id"),
        }
        observed = set()
        for table_name, column_name in expected_restrict:
            table = db.metadata.tables[table_name]
            column = table.c[column_name]
            foreign_key = next(iter(column.foreign_keys))
            observed.add((table_name, column_name))
            self.assertEqual(foreign_key.ondelete, "RESTRICT")

        self.assertEqual(observed, expected_restrict)
        self.assertEqual(User.documents.property.passive_deletes, "all")
        self.assertEqual(User.analyses.property.passive_deletes, "all")
        self.assertEqual(User.conversations.property.passive_deletes, "all")
        self.assertEqual(Conversation.messages.property.passive_deletes, "all")
        self.assertNotIn("delete", User.documents.property.cascade)
        self.assertNotIn("delete", User.analyses.property.cascade)
        self.assertNotIn("delete", User.conversations.property.cascade)
        self.assertNotIn("delete", Conversation.messages.property.cascade)
