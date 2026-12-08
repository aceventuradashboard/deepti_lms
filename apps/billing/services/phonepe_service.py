
"""PhonePe Standard Checkout V2 integration for monthly LMS fee statements."""

from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import logging
import ssl
import urllib.error
import urllib.parse
import urllib.request
import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.billing.models import (
    FeePayment,
    FeePaymentStatus,
    FeeReceipt,
    FeeReceiptDetail,
    LedgerEntryType,
    LedgerSource,
    PaymentTransaction,
    PaymentTransactionStatus,
)


class PhonePeError(Exception):
    """Raised when PhonePe cannot complete an API operation."""


logger = logging.getLogger(__name__)


def _ssl_context():
    """
    Build an SSL context with certificate verification enabled.

    PHONEPE_CA_BUNDLE can point to a PEM bundle if the local network uses
    a trusted proxy/antivirus certificate. Otherwise certifi is preferred
    when installed, with Python's system trust store as the fallback.
    """
    ca_bundle = getattr(settings, "PHONEPE_CA_BUNDLE", "")

    if ca_bundle:
        return ssl.create_default_context(cafile=ca_bundle)

    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()

    return ssl.create_default_context(cafile=certifi.where())


def _config():
    environment = getattr(settings, "PHONEPE_ENV", "SANDBOX").upper()

    if environment not in {"SANDBOX", "PRODUCTION"}:
        raise PhonePeError("PHONEPE_ENV must be SANDBOX or PRODUCTION.")

    client_id = getattr(settings, "PHONEPE_CLIENT_ID", "")
    client_version = getattr(settings, "PHONEPE_CLIENT_VERSION", "")
    client_secret = getattr(settings, "PHONEPE_CLIENT_SECRET", "")

    if not all((client_id, client_version, client_secret)):
        raise PhonePeError(
            "PhonePe credentials are not configured in the server environment."
        )

    if environment == "SANDBOX":
        return {
            "base_url": "https://api-preprod.phonepe.com/apis/pg-sandbox",
            "token_url": "https://api-preprod.phonepe.com/apis/pg-sandbox/v1/oauth/token",
            "client_id": client_id,
            "client_version": client_version,
            "client_secret": client_secret,
        }

    return {
        "base_url": "https://api.phonepe.com/apis/pg",
        "token_url": "https://api.phonepe.com/apis/identity-manager/v1/oauth/token",
        "client_id": client_id,
        "client_version": client_version,
        "client_secret": client_secret,
    }


def _request(url, method="GET", data=None, headers=None, form=False):
    payload = None
    request_headers = dict(headers or {})

    if data is not None:
        if form:
            payload = urllib.parse.urlencode(data).encode("utf-8")
            request_headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            payload = json.dumps(data).encode("utf-8")
            request_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        url,
        data=payload,
        headers=request_headers,
        method=method,
    )

    try:
        context = _ssl_context()
    except (OSError, ssl.SSLError) as exc:
        logger.exception("Could not create the SSL context for PhonePe.")
        raise PhonePeError(
            "Could not load the SSL certificate bundle for PhonePe. "
            "Check PHONEPE_CA_BUNDLE or install/update certifi."
        ) from exc

    try:
        with urllib.request.urlopen(
            req,
            timeout=25,
            context=context,
        ) as response:
            raw = response.read().decode("utf-8")

    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")

        logger.error(
            "PhonePe returned HTTP %s for %s %s. Response: %s",
            exc.code,
            method,
            url,
            detail[:1000],
        )

        raise PhonePeError(
            f"PhonePe API returned HTTP {exc.code}."
        ) from exc

    except urllib.error.URLError as exc:
        reason = exc.reason

        if isinstance(
            reason,
            (ssl.SSLCertVerificationError, ssl.SSLError),
        ):
            logger.exception(
                "PhonePe SSL certificate verification failed for %s. Reason: %s",
                url,
                reason,
            )

            raise PhonePeError(
                "PhonePe SSL certificate verification failed. "
                "Check the local CA certificates, certifi installation, "
                "or HTTPS-inspecting proxy certificate."
            ) from exc

        logger.error(
            "Could not connect to PhonePe at %s. Underlying reason: %r",
            url,
            reason,
            exc_info=True,
        )

        raise PhonePeError(
            f"Could not connect to PhonePe. Connection reason: {reason}"
        ) from exc

    except ssl.SSLError as exc:
        logger.exception(
            "PhonePe SSL error while connecting to %s.",
            url,
        )

        raise PhonePeError(
            "PhonePe SSL connection failed. Check the local certificate chain."
        ) from exc

    except TimeoutError as exc:
        logger.exception(
            "PhonePe request timed out for %s.",
            url,
        )

        raise PhonePeError(
            "PhonePe request timed out. Please try again."
        ) from exc

    try:
        parsed = json.loads(raw)

    except json.JSONDecodeError as exc:
        raise PhonePeError(
            "PhonePe returned an unreadable response."
        ) from exc

    if not isinstance(parsed, dict):
        raise PhonePeError(
            "PhonePe returned an unexpected response."
        )

    return parsed


def get_access_token(force_refresh=False):
    config = _config()

    cache_key = "billing_phonepe_oauth_token"

    cached = None if force_refresh else cache.get(cache_key)

    if cached and cached.get("access_token"):
        return cached["access_token"]

    result = _request(
        config["token_url"],
        method="POST",
        data={
            "client_id": config["client_id"],
            "client_version": config["client_version"],
            "client_secret": config["client_secret"],
            "grant_type": "client_credentials",
        },
        form=True,
    )

    access_token = result.get("access_token")
    expires_at = int(result.get("expires_at") or 0)

    if not access_token or not expires_at:
        raise PhonePeError(
            "PhonePe token response did not include a valid token and expiry."
        )

    timeout = max(
        60,
        expires_at - int(timezone.now().timestamp()) - 300,
    )

    cache.set(
        cache_key,
        {"access_token": access_token},
        timeout=timeout,
    )

    return access_token


def _authorized_request(url, method="GET", data=None):
    token = get_access_token()

    try:
        return _request(
            url,
            method=method,
            data=data,
            headers={"Authorization": f"O-Bearer {token}"},
        )

    except PhonePeError as exc:
        if "HTTP 401" not in str(exc):
            raise

        token = get_access_token(force_refresh=True)

        return _request(
            url,
            method=method,
            data=data,
            headers={"Authorization": f"O-Bearer {token}"},
        )


def create_checkout(transaction_record, redirect_url):
    config = _config()

    response = _authorized_request(
        f"{config['base_url']}/checkout/v2/pay",
        method="POST",
        data={
            "merchantOrderId": transaction_record.merchant_order_id,
            "amount": transaction_record.amount_paise,
            "expireAfter": 1200,
            "paymentFlow": {
                "type": "PG_CHECKOUT",
                "message": "LMS monthly course fee",
                "merchantUrls": {
                    "redirectUrl": redirect_url
                },
            },
            "metaInfo": {
                "udf1": str(
                    transaction_record.statement.billing_cycle
                    .academic_mapping.student_id
                ),
                "udf2": str(transaction_record.statement_id),
                "udf3": "LMS monthly fee",
            },
        },
    )

    checkout_url = response.get("redirectUrl")

    if not checkout_url:
        raise PhonePeError(
            "PhonePe did not return a checkout URL."
        )

    transaction_record.phonepe_order_id = response.get("orderId", "")
    transaction_record.redirect_url = checkout_url
    transaction_record.gateway_response = response

    transaction_record.save(
        update_fields=[
            "phonepe_order_id",
            "redirect_url",
            "gateway_response",
            "updated_at",
        ]
    )

    return checkout_url


def initiate_statement_payment(statement, parent, redirect_url):
    """Create one checkout order for the remaining payable on a statement."""

    with transaction.atomic():

        statement = type(statement).objects.select_for_update().select_related(
            "billing_cycle__academic_mapping__student"
        ).get(pk=statement.pk)

        mapping = statement.billing_cycle.academic_mapping

        if mapping.student.parent_id != parent.pk:
            raise ValidationError(
                "You are not allowed to pay this fee statement."
            )

        if statement.status not in {"APPROVED", "NOTIFIED"}:
            raise ValidationError(
                "This fee statement is not available for payment yet."
            )

        payable = (
            statement.net_payable or Decimal("0.00")
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

        if payable <= 0:
            raise ValidationError(
                "No payment is due. The advance has covered this statement."
            )

        existing_payment = getattr(statement, "payment", None)

        if existing_payment and existing_payment.status in {
            FeePaymentStatus.PAID,
            FeePaymentStatus.RECEIPT_SUBMITTED,
        }:
            raise ValidationError(
                "A payment is already recorded or awaiting verification."
            )

        if statement.receipt_details.exists():
            raise ValidationError(
                "A receipt has already been generated for this statement."
            )

        active_attempt = statement.gateway_transactions.filter(
            status__in=(
                PaymentTransactionStatus.INITIATED,
                PaymentTransactionStatus.PENDING,
            )
        ).order_by("-initiated_at").first()

        if active_attempt:
            raise ValidationError(
                "A PhonePe payment is already processing. "
                "Check its status before starting another payment."
            )

        merchant_order_id = (
            f"LMS{timezone.now():%y%m%d%H%M%S}"
            f"{uuid.uuid4().hex[:10].upper()}"
        )

        amount_paise = int(
            (payable * 100).to_integral_value(
                rounding=ROUND_HALF_UP
            )
        )

        payment_txn = PaymentTransaction.objects.create(
            statement=statement,
            merchant_order_id=merchant_order_id,
            amount=payable,
            amount_paise=amount_paise,
            status=PaymentTransactionStatus.INITIATED,
        )

    try:
        final_redirect_url = redirect_url.replace(
            "PLACEHOLDER",
            payment_txn.merchant_order_id,
        )

        checkout_url = create_checkout(
            payment_txn,
            final_redirect_url,
        )

    except Exception:
        payment_txn.status = PaymentTransactionStatus.FAILED
        payment_txn.save(
            update_fields=["status", "updated_at"]
        )
        raise

    return payment_txn, checkout_url


def _payment_details(payload):
    details = payload.get("paymentDetails") or []

    completed = next(
        (
            item for item in details
            if item.get("state") == "COMPLETED"
        ),
        None,
    )

    return completed or (details[0] if details else {})


def _mark_completed(payment_txn, status_payload):

    with transaction.atomic():

        locked = PaymentTransaction.objects.select_for_update().select_related(
            "statement__billing_cycle__academic_mapping__student",
            "statement__billing_cycle__academic_mapping__student__parent",
        ).get(pk=payment_txn.pk)

        if (
            locked.status == PaymentTransactionStatus.COMPLETED
            and hasattr(locked, "receipt")
        ):
            return locked.receipt

        detail = _payment_details(status_payload)

        paid_paise = int(
            status_payload.get("amount")
            or detail.get("amount")
            or 0
        )

        if paid_paise != locked.amount_paise:
            raise PhonePeError(
                "The amount confirmed by PhonePe does not match the fee statement."
            )

        student = locked.statement.billing_cycle.academic_mapping.student
        parent = student.parent

        transaction_id = detail.get("transactionId", "")
        payment_mode = detail.get("paymentMode", "PhonePe")
        paid_at = timezone.now()

        locked.status = PaymentTransactionStatus.COMPLETED
        locked.phonepe_order_id = status_payload.get(
            "orderId",
            locked.phonepe_order_id,
        )
        locked.transaction_id = transaction_id
        locked.payment_mode = payment_mode
        locked.status_response = status_payload
        locked.completed_at = paid_at

        locked.save(
            update_fields=[
                "status",
                "phonepe_order_id",
                "transaction_id",
                "payment_mode",
                "status_response",
                "completed_at",
                "updated_at",
            ]
        )

        receipt = FeeReceipt.objects.create(
            payment_transaction=locked,
            student=student,
            parent=parent,
            payment_date=paid_at,
            total_amount=locked.amount,
            payment_mode=payment_mode or "PhonePe",
            transaction_reference=(
                transaction_id or locked.merchant_order_id
            ),
            academic_year=str(
                locked.statement.billing_cycle.start_date.year
            ),
        )

        cycle = locked.statement.billing_cycle

        FeeReceiptDetail.objects.create(
            receipt=receipt,
            statement=locked.statement,
            billing_period_start=cycle.start_date,
            billing_period_end=cycle.end_date,
            gross_amount=locked.statement.gross_amount,
            advance_applied=locked.statement.advance_applied,
            amount_paid=locked.amount,
            description=(
                f"Monthly course fee - {cycle.start_date:%B %Y}"
            ),
        )

        fee_payment, _ = FeePayment.objects.get_or_create(
            statement=locked.statement
        )

        fee_payment.receipt = ""
        fee_payment.transaction_reference = (
            transaction_id or locked.merchant_order_id
        )
        fee_payment.parent_note = "Paid online through PhonePe."
        fee_payment.status = FeePaymentStatus.PAID
        fee_payment.verified_by = None
        fee_payment.verified_at = paid_at
        fee_payment.admin_note = (
            "Payment confirmed by PhonePe server-side order status."
        )

        fee_payment.save()

        return receipt


def refresh_transaction_status(payment_txn):
    config = _config()

    response = _authorized_request(
        f"{config['base_url']}/checkout/v2/order/"
        f"{payment_txn.merchant_order_id}/status?details=true"
    )

    state = (response.get("state") or "").upper()

    payment_txn.status_response = response

    if state == "COMPLETED":
        _mark_completed(payment_txn, response)

    elif state == "FAILED":
        payment_txn.status = PaymentTransactionStatus.FAILED
        payment_txn.save(
            update_fields=[
                "status",
                "status_response",
                "updated_at",
            ]
        )

    elif state in {"EXPIRED", "CANCELLED"}:
        payment_txn.status = PaymentTransactionStatus.EXPIRED
        payment_txn.save(
            update_fields=[
                "status",
                "status_response",
                "updated_at",
            ]
        )

    else:
        payment_txn.status = PaymentTransactionStatus.PENDING
        payment_txn.save(
            update_fields=[
                "status",
                "status_response",
                "updated_at",
            ]
        )

    return response


def validate_sha_webhook(authorization_header):
    username = getattr(settings, "PHONEPE_WEBHOOK_USERNAME", "")
    password = getattr(settings, "PHONEPE_WEBHOOK_PASSWORD", "")

    if not username or not password or not authorization_header:
        return False

    expected = hashlib.sha256(
        f"{username}:{password}".encode("utf-8")
    ).hexdigest()

    import hmac

    return hmac.compare_digest(
        expected,
        authorization_header.strip(),
    )
