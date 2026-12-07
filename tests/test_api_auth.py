import unittest

from app import create_app, db
from app.models import User


class ApiAuthenticationTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        self.client = self.app.test_client()

        self.user = User(
            email="api-user@example.org",
            full_name="API Test User",
            organization_name="API Test Organisation",
            role="user",
        )
        self.user.set_password("SecurePassword2026")
        db.session.add(self.user)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def csrf_token(self):
        response = self.client.get("/api/auth/session")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def create_account(self, email, role):
        account = User(email=email, full_name=role.replace("_", " ").title(), role=role)
        account.set_password("SecurePassword2026")
        db.session.add(account)
        db.session.commit()
        return account

    def login_as(self, account):
        response = self.client.post(
            "/api/auth/login",
            json={"email": account.email, "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": self.csrf_token()},
        )
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def test_health_endpoint_is_public(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["service"], "dpcc-flask-api")

    def test_session_endpoint_returns_anonymous_state_and_csrf_token(self):
        response = self.client.get("/api/auth/session")
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload["authenticated"])
        self.assertIsNone(payload["user"])
        self.assertTrue(payload["csrf_token"])

    def test_login_rejects_missing_csrf_token(self):
        response = self.client.post(
            "/api/auth/login",
            json={"email": self.user.email, "password": "SecurePassword2026"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"], "Missing or invalid CSRF token.")

    def test_login_rejects_invalid_credentials(self):
        response = self.client.post(
            "/api/auth/login",
            json={"email": self.user.email, "password": "incorrect"},
            headers={"X-CSRF-Token": self.csrf_token()},
        )
        self.assertEqual(response.status_code, 401)

    def test_login_establishes_flask_login_session(self):
        response = self.client.post(
            "/api/auth/login",
            json={"email": self.user.email, "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": self.csrf_token()},
        )
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["authenticated"])
        self.assertEqual(payload["user"]["id"], self.user.id)
        self.assertEqual(payload["user"]["role"], "user")
        self.assertNotIn("password", payload["user"])
        self.assertTrue(payload["csrf_token"])

        session_response = self.client.get("/api/auth/session")
        self.assertTrue(session_response.get_json()["authenticated"])

    def test_deactivated_user_cannot_login_through_api(self):
        self.user.deactivate()
        db.session.commit()

        response = self.client.post(
            "/api/auth/login",
            json={"email": self.user.email, "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": self.csrf_token()},
        )
        self.assertEqual(response.status_code, 403)

    def test_logout_requires_csrf_and_ends_session(self):
        token = self.csrf_token()
        login_response = self.client.post(
            "/api/auth/login",
            json={"email": self.user.email, "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(login_response.status_code, 200)

        missing_token_response = self.client.post("/api/auth/logout")
        self.assertEqual(missing_token_response.status_code, 400)

        rotated_token = login_response.get_json()["csrf_token"]
        logout_response = self.client.post(
            "/api/auth/logout",
            headers={"X-CSRF-Token": rotated_token},
        )
        self.assertEqual(logout_response.status_code, 200)
        self.assertFalse(logout_response.get_json()["authenticated"])
        self.assertFalse(
            self.client.get("/api/auth/session").get_json()["authenticated"]
        )

    def test_demo_login_remains_disabled_when_debug_is_off(self):
        self.app.config["ENABLE_DEMO_LOGINS"] = True
        token = self.csrf_token()

        response = self.client.post(
            "/api/auth/demo-login",
            json={"role": "admin"},
            headers={"X-CSRF-Token": token},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(User.query.count(), 1)

    def test_local_demo_quick_access_creates_admin_and_user_accounts(self):
        self.app.config["DEBUG"] = True
        self.app.config["ENABLE_DEMO_LOGINS"] = True

        for role, expected_email in (
            ("super_admin", "quick-super-admin@dpcc.test"),
            ("admin", "quick-admin@dpcc.test"),
            ("user", "quick-user@dpcc.test"),
        ):
            token = self.csrf_token()
            response = self.client.post(
                "/api/auth/demo-login",
                json={"role": role},
                headers={"X-CSRF-Token": token},
            )

            payload = response.get_json()
            self.assertEqual(response.status_code, 200)
            self.assertTrue(payload["authenticated"])
            self.assertEqual(payload["user"]["email"], expected_email)
            self.assertEqual(payload["user"]["role"], role)

            account = User.query.filter_by(email=expected_email).first()
            self.assertIsNotNone(account)
            self.assertTrue(account.is_active)
            self.assertTrue(account.password_hash)
            self.assertEqual(account.is_admin, role in {"admin", "super_admin"})
            self.assertEqual(account.is_super_admin, role == "super_admin")

            logout_response = self.client.post(
                "/api/auth/logout",
                headers={"X-CSRF-Token": payload["csrf_token"]},
            )
            self.assertEqual(logout_response.status_code, 200)

    def test_demo_login_rejects_unsupported_role(self):
        self.app.config["DEBUG"] = True
        self.app.config["ENABLE_DEMO_LOGINS"] = True
        token = self.csrf_token()

        response = self.client.post(
            "/api/auth/demo-login",
            json={"role": "owner"},
            headers={"X-CSRF-Token": token},
        )

        self.assertEqual(response.status_code, 400)

    def test_admin_cannot_create_or_manage_administrator_accounts(self):
        admin = self.create_account("admin@example.org", "admin")
        another_admin = self.create_account("another-admin@example.org", "admin")
        super_admin = self.create_account("super@example.org", "super_admin")
        token = self.login_as(admin)

        create_response = self.client.post(
            "/api/admin/users",
            json={
                "email": "new-admin@example.org",
                "full_name": "New Admin",
                "role": "admin",
                "password": "StrongPassword2026",
            },
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(create_response.status_code, 403)

        list_response = self.client.get("/api/admin/users")
        self.assertEqual(list_response.status_code, 200)
        listed_roles = {item["role"] for item in list_response.get_json()["users"]}
        self.assertEqual(listed_roles, {"user"})

        update_response = self.client.put(
            f"/api/admin/users/{super_admin.id}",
            json={"full_name": "Changed Super Admin"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(update_response.status_code, 403)

        update_admin_response = self.client.put(
            f"/api/admin/users/{another_admin.id}",
            json={"full_name": "Changed Admin"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(update_admin_response.status_code, 403)

        deactivate_admin_response = self.client.post(
            f"/api/admin/users/{another_admin.id}/deactivate",
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(deactivate_admin_response.status_code, 403)
        self.assertTrue(another_admin.is_active)

        deactivate_response = self.client.post(
            f"/api/admin/users/{super_admin.id}/deactivate",
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(deactivate_response.status_code, 403)
        self.assertTrue(super_admin.is_active)

    def test_super_admin_can_create_admin_account(self):
        super_admin = self.create_account("root@example.org", "super_admin")
        token = self.login_as(super_admin)

        response = self.client.post(
            "/api/admin/users",
            json={
                "email": "created-admin@example.org",
                "full_name": "Created Admin",
                "role": "admin",
                "password": "StrongPassword2026",
            },
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["user"]["role"], "admin")

    def test_super_admin_can_update_deactivate_and_reactivate_admin_accounts(self):
        super_admin = self.create_account("root@example.org", "super_admin")
        admin = self.create_account("managed-admin@example.org", "admin")
        self.create_account("backup-admin@example.org", "admin")
        token = self.login_as(super_admin)

        update_response = self.client.put(
            f"/api/admin/users/{admin.id}",
            json={"full_name": "Updated Admin", "role": "admin"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.get_json()["user"]["full_name"], "Updated Admin")

        deactivate_response = self.client.post(
            f"/api/admin/users/{admin.id}/deactivate",
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(deactivate_response.status_code, 200)
        self.assertFalse(admin.is_active)

        reactivate_response = self.client.post(
            f"/api/admin/users/{admin.id}/reactivate",
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(reactivate_response.status_code, 200)
        self.assertTrue(admin.is_active)

    def test_super_admin_cannot_remove_last_active_super_admin(self):
        super_admin = self.create_account("root@example.org", "super_admin")
        token = self.login_as(super_admin)

        response = self.client.post(
            f"/api/admin/users/{super_admin.id}/deactivate",
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(super_admin.is_active)

    def test_demo_login_rejects_non_loopback_proxy_client(self):
        self.app.config["DEBUG"] = True
        self.app.config["ENABLE_DEMO_LOGINS"] = True
        token = self.csrf_token()

        response = self.client.post(
            "/api/auth/demo-login",
            json={"role": "admin"},
            headers={"X-CSRF-Token": token},
            environ_overrides={"HTTP_X_FORWARDED_FOR": "203.0.113.25"},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(User.query.count(), 1)


    def test_logout_requires_authentication(self):
        response = self.client.post("/api/auth/logout")
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
