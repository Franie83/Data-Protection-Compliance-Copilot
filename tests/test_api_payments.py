import hashlib
import hmac
import json
import unittest
from unittest.mock import patch

from app import create_app, db
from app.models import (
    AuditEvent, Organization, PaymentTransaction, PaystackWebhookEvent, User,
)


class PaymentApiTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.app.config.update({
            "PAYSTACK_SECRET_KEY": "sk_test_unit_test_secret",
            "PAYSTACK_PACKAGES_JSON": json.dumps({
                "configured-assessment": {
                    "amount_minor": 250000,
                    "currency": "NGN",
                    "description": "Configured assessment package",
                }
            }),
            "APP_URL": "https://dpcc.example.test",
        })
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        self.organization = Organization(legal_name="Payment Test Organisation")
        self.user = User(
            email="payer@example.test",
            full_name="Payment User",
        )
        self.user.set_password("SecurePassword2026")
        db.session.add_all([self.organization, self.user])
        db.session.flush()
        self.user.organization_id = self.organization.id
        db.session.commit()
        self.csrf = self.client.get("/api/auth/session").get_json()["csrf_token"]
        login = self.client.post(
            "/api/auth/login",
            json={"email": self.user.email, "password": "SecurePassword2026"},
            headers={"X-CSRF-Token": self.csrf},
        )
        self.assertEqual(login.status_code, 200, login.get_json())
        self.csrf = login.get_json()["csrf_token"]

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def headers(self):
        return {"X-CSRF-Token": self.csrf}

    @patch("app.routes.payments._paystack_request")
    def test_initialization_uses_server_configured_amount_and_currency(self, mocked):
        mocked.return_value = {
            "authorization_url": "https://checkout.paystack.com/test-access",
            "access_code": "test-access",
        }
        response = self.client.post(
            "/api/payments/initialize",
            json={"package_code": "configured-assessment", "amount": 1, "currency": "USD"},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        payment = PaymentTransaction.query.one()
        self.assertEqual(payment.amount_minor, 250000)
        self.assertEqual(payment.currency, "NGN")
        self.assertEqual(payment.status, "initialized")
        self.assertEqual(mocked.call_args.kwargs["payload"]["amount"], 250000)
        self.assertEqual(mocked.call_args.kwargs["payload"]["currency"], "NGN")
        self.assertEqual(AuditEvent.query.filter_by(event_type="payment_initialized").count(), 1)

    def test_unconfigured_package_is_rejected_without_creating_payment(self):
        response = self.client.post(
            "/api/payments/initialize",
            json={"package_code": "browser-invented-price"},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PaymentTransaction.query.count(), 0)

    def test_initialization_requires_csrf(self):
        response = self.client.post(
            "/api/payments/initialize",
            json={"package_code": "configured-assessment"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PaymentTransaction.query.count(), 0)

    @patch("app.routes.payments._paystack_request")
    def test_server_verification_marks_only_matching_success_as_paid(self, mocked):
        payment = self._make_payment()
        mocked.return_value = {
            "id": 12345, "reference": payment.reference, "amount": 250000,
            "currency": "NGN", "status": "success",
            "paid_at": "2026-12-07T10:00:00.000Z",
        }
        response = self.client.get(f"/api/payments/verify/{payment.reference}")
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(response.get_json()["verified"])
        self.assertEqual(db.session.get(PaymentTransaction, payment.id).status, "paid")
        self.assertEqual(AuditEvent.query.filter_by(event_type="payment_verified_paid").count(), 1)

    @patch("app.routes.payments._paystack_request")
    def test_server_verification_rejects_amount_mismatch(self, mocked):
        payment = self._make_payment()
        mocked.return_value = {
            "id": 12345, "reference": payment.reference, "amount": 1,
            "currency": "NGN", "status": "success",
        }
        response = self.client.get(f"/api/payments/verify/{payment.reference}")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(db.session.get(PaymentTransaction, payment.id).status, "initialized")

    def test_webhook_requires_valid_hmac_signature(self):
        response = self.client.post(
            "/api/payments/webhook",
            data=json.dumps({"event": "charge.success"}),
            headers={"x-paystack-signature": "invalid"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(PaystackWebhookEvent.query.count(), 0)

    def test_signed_webhook_marks_matching_payment_paid_and_is_idempotent(self):
        payment = self._make_payment()
        payload = {
            "event": "charge.success",
            "data": {
                "id": 98765, "reference": payment.reference,
                "amount": 250000, "currency": "NGN", "status": "success",
                "paid_at": "2026-12-07T10:00:00.000Z",
            },
        }
        raw = json.dumps(payload).encode()
        signature = hmac.new(
            b"sk_test_unit_test_secret", raw, hashlib.sha512
        ).hexdigest()
        headers = {
            "x-paystack-signature": signature,
            "Content-Type": "application/json",
        }
        first = self.client.post("/api/payments/webhook", data=raw, headers=headers)
        second = self.client.post("/api/payments/webhook", data=raw, headers=headers)
        self.assertEqual(first.status_code, 200, first.get_json())
        self.assertEqual(second.status_code, 200, second.get_json())
        self.assertTrue(second.get_json()["duplicate"])
        self.assertEqual(db.session.get(PaymentTransaction, payment.id).status, "paid")
        self.assertEqual(PaystackWebhookEvent.query.count(), 1)

    def _make_payment(self):
        payment = PaymentTransaction(
            organization_id=self.organization.id,
            user_id=self.user.id,
            provider="paystack",
            reference="dpcc-payment-reference-001",
            amount_minor=250000,
            currency="NGN",
            package_code="configured-assessment",
            status="initialized",
        )
        db.session.add(payment)
        db.session.commit()
        return payment


if __name__ == "__main__":
    unittest.main()
