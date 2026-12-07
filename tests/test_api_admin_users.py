import unittest

from app import create_app, db
from app.models import AuditEvent, User


class AdminUserApiTestCase(unittest.TestCase):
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
        self.member = User(
            email="member@example.org",
            full_name="Organisation Member",
            organization_name="Example Organisation",
            role="user",
        )
        self.member.set_password("SecurePassword2026")
        db.session.add_all([self.admin, self.member])
        db.session.commit()
        self.csrf_token = ""

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def sign_in(self, email="admin@example.org"):
        initial = self.client.get("/api/auth/session")
        token = initial.get_json()["csrf_token"]
        response = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(response.status_code, 200)
        self.csrf_token = response.get_json()["csrf_token"]

    def headers(self):
        return {"X-CSRF-Token": self.csrf_token}

    def test_admin_can_list_database_accounts_without_password_hashes(self):
        self.sign_in()
        response = self.client.get("/api/admin/users")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()["users"]
        self.assertEqual({item["email"] for item in payload}, {
            "admin@example.org", "member@example.org"
        })
        self.assertNotIn("password_hash", payload[0])

    def test_anonymous_user_cannot_list_accounts(self):
        response = self.client.get("/api/admin/users")
        self.assertEqual(response.status_code, 401)

    def test_standard_user_cannot_list_or_create_accounts(self):
        self.sign_in("member@example.org")
        response = self.client.get("/api/admin/users")
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            "/api/admin/users",
            json={
                "email": "intruder@example.org",
                "full_name": "Intruder",
                "password": "StrongPassword2026",
                "role": "admin",
            },
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 403)
        self.assertIsNone(User.query.filter_by(email="intruder@example.org").first())

    def test_create_requires_csrf_and_strong_initial_password(self):
        self.sign_in()
        payload = {
            "email": "new.user@example.org",
            "full_name": "New User",
            "password": "short",
            "role": "user",
        }
        response = self.client.post("/api/admin/users", json=payload)
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            "/api/admin/users", json=payload, headers=self.headers()
        )
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(User.query.filter_by(email="new.user@example.org").first())

    def test_admin_can_create_real_flask_account_and_audit_event(self):
        self.sign_in()
        response = self.client.post(
            "/api/admin/users",
            json={
                "email": "NEW.USER@example.org",
                "full_name": "New User",
                "organization_name": "New Organisation",
                "password": "StrongPassword2026",
                "role": "user",
            },
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 201)
        payload = response.get_json()["user"]
        self.assertEqual(payload["email"], "new.user@example.org")
        self.assertNotIn("password_hash", payload)
        created = User.query.filter_by(email="new.user@example.org").one()
        self.assertTrue(created.check_password("StrongPassword2026"))
        event = AuditEvent.query.filter_by(
            event_type="account_created", entity_id=str(created.id)
        ).one()
        self.assertEqual(event.actor_id, self.admin.id)

    def test_duplicate_email_is_rejected_case_insensitively(self):
        self.sign_in()
        response = self.client.post(
            "/api/admin/users",
            json={
                "email": "MEMBER@example.org",
                "full_name": "Duplicate",
                "password": "StrongPassword2026",
                "role": "user",
            },
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 409)

    def test_admin_can_update_profile_and_audit_change(self):
        self.sign_in()
        response = self.client.put(
            f"/api/admin/users/{self.member.id}",
            json={
                "email": "updated@example.org",
                "full_name": "Updated Member",
                "organization_name": "Updated Organisation",
                "role": "user",
            },
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200)
        db.session.refresh(self.member)
        self.assertEqual(self.member.email, "updated@example.org")
        self.assertEqual(self.member.full_name, "Updated Member")
        self.assertEqual(self.member.organization_name, "Updated Organisation")
        self.assertEqual(
            AuditEvent.query.filter_by(
                event_type="account_updated", entity_id=str(self.member.id)
            ).count(),
            1,
        )

    def test_last_active_admin_cannot_be_demoted_or_deactivated(self):
        self.sign_in()
        demote = self.client.put(
            f"/api/admin/users/{self.admin.id}",
            json={"role": "user"},
            headers=self.headers(),
        )
        self.assertEqual(demote.status_code, 400)
        deactivate = self.client.post(
            f"/api/admin/users/{self.admin.id}/deactivate",
            headers=self.headers(),
        )
        self.assertEqual(deactivate.status_code, 400)
        db.session.refresh(self.admin)
        self.assertTrue(self.admin.is_active)
        self.assertTrue(self.admin.is_admin)

    def test_admin_can_deactivate_and_reactivate_account_without_deleting_it(self):
        self.sign_in()
        response = self.client.post(
            f"/api/admin/users/{self.member.id}/deactivate",
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200)
        db.session.refresh(self.member)
        self.assertFalse(self.member.is_active)
        self.assertIsNotNone(self.member.deactivated_at)
        self.assertIsNotNone(db.session.get(User, self.member.id))

        response = self.client.post(
            f"/api/admin/users/{self.member.id}/reactivate",
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200)
        db.session.refresh(self.member)
        self.assertTrue(self.member.is_active)
        self.assertIsNone(self.member.deactivated_at)
        self.assertEqual(
            AuditEvent.query.filter_by(
                entity_id=str(self.member.id),
                event_type="account_deactivated",
            ).count(),
            1,
        )
        self.assertEqual(
            AuditEvent.query.filter_by(
                entity_id=str(self.member.id),
                event_type="account_reactivated",
            ).count(),
            1,
        )

    def test_administrator_cannot_deactivate_self(self):
        self.sign_in()
        response = self.client.post(
            f"/api/admin/users/{self.admin.id}/deactivate",
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 400)
        db.session.refresh(self.admin)
        self.assertTrue(self.admin.is_active)

    def test_public_registration_cannot_grant_administrator_role(self):
        response = self.client.post(
            "/auth/register",
            data={
                "email": "public@example.org",
                "full_name": "Public Registrant",
                "password": "StrongPassword2026",
                "organization_name": "Public Organisation",
                "access_code": "EDOSECURITY2026",
            },
        )
        self.assertEqual(response.status_code, 302)
        registered = User.query.filter_by(email="public@example.org").one()
        self.assertEqual(registered.role, "user")


if __name__ == "__main__":
    unittest.main()
