import unittest
import os
from app import create_app, db
from app.models import User

class BasicTestCase(unittest.TestCase):
    """Core system test suites auditing general system integrity configurations."""

    def setUp(self):
        """Sets up testing environments and boots in-memory SQLite repositories."""
        # Establish testing app context
        self.app = create_app('testing')
        self.app_context = self.app.app_context()
        self.app_context.push()
        
        # Instantiate in-memory database tables
        db.create_all()
        
        # Build test driver client
        self.client = self.app.test_client()

    def tearDown(self):
        """Tears down repositories and cleans context structures."""
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_app_exists(self):
        """Assures correct instantiation of app context factories."""
        self.assertFalse(self.app is None)

    def test_app_is_testing(self):
        """Assures environment values have been properly mapped."""
        self.assertTrue(self.app.config['TESTING'])

    def test_password_hashing(self):
        """Audits custom bcrypt-level security hashing utilities inside the User model."""
        user = User(email="officer@edo.gov.ng", full_name="Omosede Aliyu")
        user.set_password("SecurePassword2026")
        
        # Confirm password verification rules
        self.assertTrue(user.check_password("SecurePassword2026"))
        self.assertFalse(user.check_password("WrongPassword"))
        self.assertNotEqual(user.password_hash, "SecurePassword2026")

    def test_public_endpoints(self):
        """Audits route resolution and successful HTTP responses of marketing layouts."""
        # Audits home page access
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Edo Compliance Copilot", response.data)

        # Audits pricing grids access
        response = self.client.get('/pricing')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Corporate Standard", response.data)

    def test_authentication_access_controls(self):
        """Audits redirects for unauthenticated routes requiring logins."""
        response = self.client.get('/upload/')
        # Login required redirects to sign in
        self.assertEqual(response.status_code, 302)
        
        response = self.client.get('/chat/')
        self.assertEqual(response.status_code, 302)
        
        response = self.client.get('/analysis/')
        self.assertEqual(response.status_code, 302)

if __name__ == '__main__':
    unittest.main()
