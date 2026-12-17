"""عميل واجهة التجار في ترياق بنك. المبالغ بالليرة هنا، وبالقروش (×100) لدى البنك.

الاتصال يمر عبر `transport` لتضع الاختبارات بنكاً وهمياً مكانه.
"""
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
from decimal import Decimal

from django.conf import settings


class BankError(Exception):
    """رفض البنك أو تعذّر الوصول إليه. الرسالة عربية للعرض.

    unknown=True: لا نعرف هل تمت العملية، فلا يجوز اعتبارها فاشلة؛ تُعاد بالمفتاح نفسه.
    """

    def __init__(self, message, code=None, unknown=False):
        super().__init__(message)
        self.code, self.unknown = code, unknown


def enabled():
    return bool(settings.TERYAQ_BANK_URL and settings.TERYAQ_BANK_API_KEY)


def to_minor(amount):
    return int((Decimal(amount) * 100).quantize(Decimal("1")))


def http_transport(method, url, headers, body):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=settings.TERYAQ_BANK_TIMEOUT) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


transport = http_transport


def _send(method, path, body=None, key=None):
    if not enabled():
        raise BankError("الدفع عبر ترياق بنك غير مفعّل.")
    headers = {"Authorization": f"Bearer {settings.TERYAQ_BANK_API_KEY}", "Accept": "application/json",
               "Content-Type": "application/json"}
    if key:
        headers["Idempotency-Key"] = str(key)
    try:
        status, payload = transport(method, f"{settings.TERYAQ_BANK_URL.rstrip('/')}/api/v1/merchant-api/{path}", headers, body)
    except (OSError, ValueError):
        raise BankError("تعذّر الوصول إلى ترياق بنك. حاول بعد قليل.", unknown=True)
    if status >= 300:
        err = (payload or {}).get("error") or {}
        if status == 401:
            raise BankError("ربط النادي مع ترياق بنك غير صالح. راجع الإدارة.", err.get("code"))
        raise BankError(err.get("message") or "رفض ترياق بنك العملية.", err.get("code"), unknown=status >= 500 or status == 429)
    return payload["data"]


def create_payment(*, amount, reference, description, key):
    return _send("POST", "payments", {"amount_minor": to_minor(amount), "reference": reference, "description": description[:140]}, key)


def get_payment(intent_id):
    return _send("GET", f"payments/{intent_id}")


def create_mandate(*, max_amount, interval_days, reference, description, key):
    return _send("POST", "mandates", {"max_amount_minor": to_minor(max_amount), "interval_days": interval_days,
                                      "reference": reference, "description": description[:140]}, key)


def get_mandate(mandate_id):
    return _send("GET", f"mandates/{mandate_id}")


def cancel_mandate(mandate_id):
    return _send("POST", f"mandates/{mandate_id}/cancel", {})


def charge_mandate(mandate_id, *, amount, reference, description, key):
    return _send("POST", f"mandates/{mandate_id}/charges",
                 {"amount_minor": to_minor(amount), "reference": reference, "description": description[:140]}, key)


def sign(body, secret, t=None):
    t = int(t or time.time())
    return f"t={t},v1=" + hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()


def verify_signature(header, body, secret, tolerance=300):
    """`Teryaq-Signature: t={unix},v1={hex}`؛ hex = HMAC-SHA256(secret, "{t}.{body}")."""
    try:
        t = int(dict(p.split("=", 1) for p in header.split(","))["t"])
    except (AttributeError, KeyError, ValueError):
        return False
    if not secret or abs(time.time() - t) > tolerance:
        return False
    return hmac.compare_digest(sign(body, secret, t).encode(), header.encode())
