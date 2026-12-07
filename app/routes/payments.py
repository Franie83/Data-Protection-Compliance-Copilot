"""Server-verified Paystack payment APIs.

Payment amounts and currencies are supplied only by trusted deployment
configuration. A browser-supplied amount is never accepted.
"""
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import AuditEvent, Organization, PaystackWebhookEvent, PaymentTransaction

bp = Blueprint("payments", __name__, url_prefix="/api/payments")


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _csrf_ok():
    expected = request.cookies.get("session")  # session validation is performed below
    del expected
    from flask import session
    import hmac as _hmac

    stored = session.get("api_csrf_token", "")
    supplied = request.headers.get("X-CSRF-Token", "")
    return bool(stored and supplied and _hmac.compare_digest(stored, supplied))


def _auth_error():
    if not current_user.is_authenticated:
        return jsonify({"error": "Authentication is required."}), 401
    if current_user.is_admin:
        return jsonify({"error": "Platform administrators cannot purchase organisation assessments."}), 403
    if not current_user.organization_id or db.session.get(Organization, current_user.organization_id) is None:
        return jsonify({"error": "Complete your organisation profile before making a payment."}), 409
    return None


def _packages():
    raw = current_app.config.get("PAYSTACK_PACKAGES_JSON", "")
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        current_app.logger.error("PAYSTACK_PACKAGES_JSON is not valid JSON.")
        return {}
    if not isinstance(value, dict):
        return {}
    valid = {}
    for code, item in value.items():
        if not isinstance(code, str) or not code or len(code) > 80 or not isinstance(item, dict):
            continue
        amount = item.get("amount_minor")
        currency = item.get("currency")
        description = item.get("description", "")
        if (
            isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0
            or not isinstance(currency, str) or len(currency) != 3
            or not currency.isalpha()
            or not isinstance(description, str) or len(description) > 255
        ):
            continue
        valid[code] = {
            "package_code": code,
            "amount_minor": amount,
            "currency": currency.upper(),
            "description": description,
        }
    return valid


def _paystack_request(path, method="GET", payload=None):
    secret = current_app.config.get("PAYSTACK_SECRET_KEY")
    if not secret:
        raise RuntimeError("Paystack secret key is not configured.")
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = Request(
        "https://api.paystack.co" + path,
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(req, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        current_app.logger.warning("Paystack API returned HTTP %s.", exc.code)
        raise RuntimeError("Paystack could not complete the payment request.") from exc
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        current_app.logger.warning("Paystack request failed: %s", exc)
        raise RuntimeError("Paystack is temporarily unavailable. Please try again.") from exc
    if not isinstance(result, dict) or result.get("status") is not True:
        raise RuntimeError("Paystack did not accept the payment request.")
    return result.get("data") or {}


def _payment_payload(payment):
    return {
        "id": payment.id,
        "reference": payment.reference,
        "package_code": payment.package_code,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
        "status": payment.status,
        "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
        "created_at": payment.created_at.isoformat() if payment.created_at else None,
    }


def _audit(payment, event_type, details):
    event = AuditEvent(
        organization_id=payment.organization_id,
        actor_id=payment.user_id,
        event_type=event_type,
        entity_type="PaymentTransaction",
        entity_id=str(payment.id),
    )
    event.set_details(details)
    db.session.add(event)


def _mark_paid(payment, provider_data, source):
    """Apply a successful provider result only when amount/currency/reference match."""
    if (
        provider_data.get("status") != "success"
        or provider_data.get("reference") != payment.reference
        or provider_data.get("amount") != payment.amount_minor
        or str(provider_data.get("currency", "")).upper() != payment.currency.upper()
    ):
        return False
    if payment.status == "paid":
        return True
    paid_at = provider_data.get("paid_at")
    parsed_paid_at = None
    if isinstance(paid_at, str):
        try:
            parsed_paid_at = datetime.fromisoformat(paid_at.replace("Z", "+00:00"))
            if parsed_paid_at.tzinfo:
                parsed_paid_at = parsed_paid_at.astimezone(timezone.utc).replace(tzinfo=None)
        except ValueError:
            parsed_paid_at = None
    payment.status = "paid"
    payment.provider_transaction_id = str(provider_data.get("id") or "")[:120] or None
    payment.paid_at = parsed_paid_at or _now()
    payment.set_verification({
        "source": source,
        "reference": payment.reference,
        "provider_transaction_id": payment.provider_transaction_id,
        "amount": payment.amount_minor,
        "currency": payment.currency,
        "status": "success",
        "paid_at": payment.paid_at.isoformat(),
        "gateway_response": str(provider_data.get("gateway_response") or "")[:255],
        "channel": str(provider_data.get("channel") or "")[:50],
    })
    _audit(payment, "payment_verified_paid", {
        "reference": payment.reference,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
        "verification_source": source,
    })
    return True


@bp.get("/packages")
def list_payment_packages():
    denied = _auth_error()
    if denied:
        return denied
    packages = _packages()
    if not packages:
        return jsonify({"error": "No valid assessment packages are configured. Contact the platform administrator."}), 503
    return jsonify({"packages": list(packages.values())})


@bp.post("/initialize")
def initialize_payment():
    denied = _auth_error()
    if denied:
        return denied
    if not _csrf_ok():
        return jsonify({"error": "Missing or invalid CSRF token."}), 400
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON payment request is required."}), 400
    package_code = data.get("package_code")
    package = _packages().get(package_code) if isinstance(package_code, str) else None
    if package is None:
        return jsonify({"error": "Select a currently configured assessment package."}), 400
    app_url = current_app.config.get("APP_URL", "").rstrip("/")
    if not app_url.startswith("https://") and not current_app.testing:
        return jsonify({"error": "A secure HTTPS APP_URL must be configured before payments can be enabled."}), 503
    if not app_url:
        return jsonify({"error": "APP_URL must be configured before payments can be enabled."}), 503
    email = current_user.email.strip().lower()
    reference = "dpcc_" + secrets.token_urlsafe(24).replace("-", "").replace("_", "")[:40]
    payment = PaymentTransaction(
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        provider="paystack",
        reference=reference,
        amount_minor=package["amount_minor"],
        currency=package["currency"],
        package_code=package_code,
        status="initialized",
    )
    try:
        db.session.add(payment)
        db.session.flush()
        provider_data = _paystack_request("/transaction/initialize", method="POST", payload={
            "email": email,
            "amount": package["amount_minor"],
            "currency": package["currency"],
            "reference": reference,
            "callback_url": app_url + "/payment/callback",
            "metadata": {
                "payment_id": payment.id,
                "organization_id": payment.organization_id,
                "user_id": payment.user_id,
                "package_code": package_code,
            },
        })
        authorization_url = provider_data.get("authorization_url")
        access_code = provider_data.get("access_code")
        if not isinstance(authorization_url, str) or not authorization_url.startswith("https://"):
            raise RuntimeError("Paystack returned an invalid checkout URL.")
        payment.set_verification({
            "source": "initialization",
            "access_code": str(access_code or "")[:120],
            "authorization_url": authorization_url,
        })
        _audit(payment, "payment_initialized", {
            "reference": reference,
            "package_code": package_code,
            "amount_minor": payment.amount_minor,
            "currency": payment.currency,
        })
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.warning("Paystack initialization failed: %s", exc)
        return jsonify({"error": str(exc) if isinstance(exc, RuntimeError) else "Payment initialization failed. Please try again."}), 502
    return jsonify({
        "payment": _payment_payload(payment),
        "authorization_url": authorization_url,
        "access_code": access_code,
    }), 201


@bp.get("/verify/<reference>")
def verify_payment(reference):
    denied = _auth_error()
    if denied:
        return denied
    if not reference or len(reference) > 120:
        return jsonify({"error": "Invalid payment reference."}), 400
    payment = PaymentTransaction.query.filter_by(
        reference=reference,
        user_id=current_user.id,
        organization_id=current_user.organization_id,
        provider="paystack",
    ).first()
    if payment is None:
        return jsonify({"error": "Payment reference not found."}), 404
    if payment.status == "paid":
        return jsonify({"payment": _payment_payload(payment), "verified": True})
    try:
        provider_data = _paystack_request("/transaction/verify/" + quote(reference, safe=""))
        if provider_data.get("status") == "success":
            if not _mark_paid(payment, provider_data, "server_verification"):
                db.session.rollback()
                return jsonify({"error": "Paystack verification details did not match the expected payment.", "verified": False}), 409
        elif provider_data.get("status") in ("failed", "abandoned"):
            payment.status = provider_data.get("status")
            payment.set_verification({"source": "server_verification", "status": payment.status})
        db.session.commit()
    except RuntimeError as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 502
    return jsonify({
        "payment": _payment_payload(payment),
        "verified": payment.status == "paid",
    })


@bp.post("/webhook")
def paystack_webhook():
    """Verify Paystack's HMAC-SHA512 signature and process charge events idempotently."""
    secret = current_app.config.get("PAYSTACK_SECRET_KEY")
    raw = request.get_data(cache=True)
    signature = request.headers.get("x-paystack-signature", "")
    if not secret or not signature:
        return jsonify({"error": "Invalid webhook signature."}), 401
    expected = hmac.new(secret.encode("utf-8"), raw, hashlib.sha512).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return jsonify({"error": "Invalid webhook signature."}), 401
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return jsonify({"error": "Invalid webhook payload."}), 400
    if not isinstance(payload, dict) or not isinstance(payload.get("event"), str):
        return jsonify({"error": "Invalid webhook payload."}), 400
    event_type = payload["event"][:100]
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    reference = data.get("reference")
    transaction_id = str(data.get("id") or "")[:120]
    event_id = (event_type + ":" + str(reference or "none") + ":" + (transaction_id or "none"))[:160]
    digest = hashlib.sha256(raw).hexdigest()
    existing = PaystackWebhookEvent.query.filter_by(event_id=event_id).first()
    if existing:
        return jsonify({"received": True, "duplicate": True}), 200
    event = PaystackWebhookEvent(
        event_id=event_id,
        event_type=event_type,
        transaction_reference=str(reference)[:120] if reference else None,
        payload_sha256=digest,
        processing_status="received",
    )
    db.session.add(event)
    try:
        db.session.flush()
        if event_type == "charge.success" and isinstance(reference, str):
            payment = PaymentTransaction.query.filter_by(
                reference=reference, provider="paystack"
            ).with_for_update().first()
            if payment is None:
                event.processing_status = "unmatched"
            elif _mark_paid(payment, data, "signed_webhook"):
                event.processing_status = "processed"
                event.processed_at = _now()
            else:
                event.processing_status = "rejected"
                event.failure_reason = "Signed event did not match the expected successful amount, currency, or reference."
        else:
            event.processing_status = "ignored"
            event.processed_at = _now()
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"received": True, "duplicate": True}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Paystack webhook processing failed.")
        return jsonify({"error": "Webhook processing failed."}), 500
    return jsonify({"received": True}), 200
