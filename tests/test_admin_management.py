import unittest

from app import create_app, db
from app.models import AuditEvent, User


class AdminAccountManagementTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        self.client = self.app.test_client()

        self.admin = User(
            email="admin@example.org",
            full_name="Platform Administrator",
            role="admin",
        )
        self.admin.set_password("SecurePassword2026")
        self.user = User(
            email="member@example.org",
            full_name="Organisation Member",
            role="user",
            organization_name="Example Organisation",
        )
        self.user.set_password("SecurePassword2026")
        db.session.add_all([self.admin, self.user])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def sign_in(self, email="admin@example.org"):
        return self.client.post(
            "/auth/login",
            data={"email": email, "password": "SecurePassword2026"},
        )

    def post_account_action(self, url):
        self.client.get("/admin/users")
        with self.client.session_transaction() as session:
            token = session.get("account_management_csrf")
        return self.client.post(url, data={"csrf_token": token})

    def test_admin_can_view_account_management(self):
        self.sign_in()
        response = self.client.get("/admin/users")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Account Management", response.data)
        self.assertIn(b"member@example.org", response.data)

    def test_admin_can_deactivate_account_and_audit_action(self):
        self.sign_in()
        response = self.post_account_action(f"/admin/users/{self.user.id}/deactivate")
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.user)
        self.assertFalse(self.user.is_active)
        self.assertIsNotNone(self.user.deactivated_at)

        event = AuditEvent.query.filter_by(
            event_type="account_deactivated",
            entity_type="User",
            entity_id=str(self.user.id),
        ).one()
        self.assertEqual(event.actor_id, self.admin.id)
        self.assertEqual(event.details["target_email"], self.user.email)
        self.assertFalse(event.details["new_is_active"])

    def test_admin_can_reactivate_account_and_audit_action(self):
        self.user.deactivate()
        db.session.commit()
        self.sign_in()

        response = self.post_account_action(f"/admin/users/{self.user.id}/reactivate")
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.user)
        self.assertTrue(self.user.is_active)
        self.assertIsNone(self.user.deactivated_at)

        event = AuditEvent.query.filter_by(
            event_type="account_reactivated",
            entity_type="User",
            entity_id=str(self.user.id),
        ).one()
        self.assertEqual(event.actor_id, self.admin.id)
        self.assertTrue(event.details["new_is_active"])

    def test_account_actions_reject_missing_csrf_token(self):
        self.sign_in()
        response = self.client.post(f"/admin/users/{self.user.id}/deactivate")
        self.assertEqual(response.status_code, 400)
        db.session.refresh(self.user)
        self.assertTrue(self.user.is_active)

    def test_admin_cannot_deactivate_own_account(self):
        self.sign_in()
        response = self.post_account_action(f"/admin/users/{self.admin.id}/deactivate")
        self.assertEqual(response.status_code, 302)
        db.session.refresh(self.admin)
        self.assertTrue(self.admin.is_active)
        self.assertEqual(
            AuditEvent.query.filter_by(event_type="account_deactivated").count(),
            0,
        )

    def test_non_admin_cannot_manage_accounts(self):
        self.sign_in("member@example.org")
        response = self.client.get("/admin/users")
        self.assertEqual(response.status_code, 403)

        response = self.client.post(f"/admin/users/{self.user.id}/deactivate")
        self.assertEqual(response.status_code, 403)
        db.session.refresh(self.user)
        self.assertTrue(self.user.is_active)

    def test_repeated_deactivation_does_not_create_duplicate_audit_event(self):
        self.sign_in()
        self.post_account_action(f"/admin/users/{self.user.id}/deactivate")
        self.post_account_action(f"/admin/users/{self.user.id}/deactivate")
        self.assertEqual(
            AuditEvent.query.filter_by(event_type="account_deactivated").count(),
            1,
        )


if __name__ == "__main__":
    unittest.main()
