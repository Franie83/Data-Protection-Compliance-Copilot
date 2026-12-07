import unittest

from app import create_app, db
from app.models import User


class AdminBootstrapCommandTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()
        self.runner = self.app.test_cli_runner()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_create_admin_command_bootstraps_first_active_administrator(self):
        result = self.runner.invoke(
            args=["create-admin"],
            input=(
                "bootstrap@example.org\n"
                "Bootstrap Administrator\n"
                "StrongPassword2026\n"
                "StrongPassword2026\n"
            ),
        )
        self.assertEqual(result.exit_code, 0, result.output)
        administrator = User.query.filter_by(
            email="bootstrap@example.org"
        ).one()
        self.assertEqual(administrator.role, "admin")
        self.assertTrue(administrator.is_active)
        self.assertTrue(administrator.check_password("StrongPassword2026"))
        self.assertNotIn("StrongPassword2026", result.output)
        self.assertIn("created successfully", result.output)

    def test_create_admin_command_refuses_to_create_another_active_admin(self):
        existing = User(
            email="existing@example.org",
            full_name="Existing Administrator",
            role="admin",
        )
        existing.set_password("StrongPassword2026")
        db.session.add(existing)
        db.session.commit()

        result = self.runner.invoke(args=["create-admin"])
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("An active administrator already exists", result.output)
        self.assertEqual(User.query.filter_by(role="admin", is_active=True).count(), 1)


if __name__ == "__main__":
    unittest.main()
