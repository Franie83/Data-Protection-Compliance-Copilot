import unittest
import os
from app import create_app, db
from app.models import User

class BasicTestCase(unittest.TestCase):
    """Core system test suites auditing general system integrity configurations."""

    def setUp(self):
        """Sets up testing environments and boots in-memory SQLite repositories."""
        self.app = create_app('testing')
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        self.client = self.app.test_client()

    def tearDown(self):
        """Tears down repositories and cleans context structures."""
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_app_exists(self):
        self.assertFalse(self.app is None)

    def test_app_is_testing(self):
        self.assertTrue(self.app.config['TESTING'])

    def test_password_hashing(self):
        user = User(email="officer@example.org", full_name="Test Officer")
        user.set_password("SecurePassword2026")
        self.assertTrue(user.check_password("SecurePassword2026"))
        self.assertFalse(user.check_password("WrongPassword"))
        self.assertNotEqual(user.password_hash, "SecurePassword2026")

    def test_deactivated_account_cannot_sign_in(self):
        user = User(email="inactive@example.org", full_name="Inactive Officer")
        user.set_password("SecurePassword2026")
        user.deactivate()
        db.session.add(user)
        db.session.commit()

        response = self.client.post(
            "/auth/login",
            data={"email": user.email, "password": "SecurePassword2026"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"deactivated", response.data.lower())
        self.assertFalse(user.is_active)
        self.assertIsNotNone(user.deactivated_at)

    def test_existing_session_is_invalidated_after_account_deactivation(self):
        user = User(email="session@example.org", full_name="Session Officer")
        user.set_password("SecurePassword2026")
        db.session.add(user)
        db.session.commit()

        login_response = self.client.post(
            "/auth/login",
            data={"email": user.email, "password": "SecurePassword2026"},
        )
        self.assertEqual(login_response.status_code, 302)

        user.deactivate()
        db.session.commit()

        response = self.client.get("/upload/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/auth/login", response.headers["Location"])

        with self.client.session_transaction() as session:
            self.assertNotIn("_user_id", session)

    def test_public_endpoints(self):
        """Checks public marketing pages and the current DPCC product positioning."""
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Data Protection Compliance Copilot", response.data)
        self.assertIn(b"Nigeria Data Protection Act 2023", response.data)
        self.assertIn(b"General Application and Implementation Directive 2025", response.data)
        self.assertNotIn(b"Edo State Digital Policy", response.data)
        self.assertNotIn(b"NDPR 2019", response.data)

        response = self.client.get('/pricing')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Corporate Standard", response.data)

    def test_authentication_access_controls(self):
        response = self.client.get('/upload/')
        self.assertEqual(response.status_code, 302)
        response = self.client.get('/chat/')
        self.assertEqual(response.status_code, 302)
        response = self.client.get('/analysis/')
        self.assertEqual(response.status_code, 302)

if __name__ == '__main__':
    unittest.main()
