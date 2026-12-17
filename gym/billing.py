"""الدفع عبر ترياق بنك: دفعة من التطبيق، وخصم تلقائي عند انتهاء الاشتراك.

المال يتحرك لدى البنك فقط. هنا نسجّل الدفعة والاشتراك مرة واحدة مهما تكرر خبر النجاح
(رد الطلب، أو الإشعار، أو السؤال الدوري).
"""
import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import bank
from .models import BankCharge, BankMandate, Payment, Subscription

# بعد انتهاء الاشتراك نحاول الخصم مرة كل يوم خلال هذه المدة، ثم نوقف التلقائي
GRACE_DAYS = 7


# ---------------------------------------------------------------- دفعة من التطبيق
def start_payment(member, plan=None, subscription=None):
    """طلب دفع: اشتراك جديد بباقة، أو سداد المتبقي على اشتراك."""
    amount = subscription.balance if subscription else plan.price
    plan = plan or subscription.plan
    charge = BankCharge(member=member, plan=plan, subscription=subscription, for_balance=subscription is not None, amount=amount)
    data = bank.create_payment(amount=amount, reference=f"gym-{charge.key.hex[:12]}", key=charge.key,
                               description=f"سداد متبقي اشتراك {plan.name}" if subscription else f"اشتراك {plan.name}")
    charge.intent_id, charge.qr_payload = data["id"], data["qr_payload"]
    charge.save()
    return charge


def settle(charge_pk, amount_minor):
    """البنك يقول إن العملية دُفعت: سجّل الدفعة (والاشتراك الجديد) مرة واحدة."""
    with transaction.atomic():
        charge = BankCharge.objects.select_related("member", "plan", "subscription").get(pk=charge_pk)
        if charge.status == "succeeded":
            return charge
        if amount_minor != bank.to_minor(charge.amount):
            charge.error = f"مبلغ مختلف لدى البنك: {amount_minor}"
            charge.save(update_fields=["error"])
            return charge
        sub = charge.subscription
        if not charge.for_balance:
            sub = Subscription.objects.create(member=charge.member, plan=charge.plan, start_date=charge.member.next_start_date,
                                              price=charge.amount)
        charge.payment = Payment.objects.create(
            member=charge.member, subscription=sub, amount=charge.amount, method="teryaq",
            note=f"{'خصم تلقائي' if charge.mandate_id else 'ترياق بنك'} — {charge.plan.name}",
        )
        charge.subscription, charge.status, charge.error = sub, "succeeded", ""
        charge.save()
        return charge


def apply_payment(data):
    """حالة عملية كما يصفها البنك (من إشعار أو سؤال)."""
    charge = BankCharge.objects.filter(intent_id=data.get("id")).first()
    if charge is None:
        return None
    if data.get("status") == "succeeded":
        return settle(charge.pk, data.get("amount_minor"))
    if data.get("status") in ("cancelled", "expired"):
        BankCharge.objects.filter(pk=charge.pk, status="pending").update(status="closed")
        charge.refresh_from_db()
    return charge


def refresh_charge(charge):
    if charge.status == "pending" and charge.intent_id:
        return apply_payment(bank.get_payment(charge.intent_id)) or charge
    return charge


# ---------------------------------------------------------------- الخصم التلقائي
def start_mandate(member, plan):
    """يطلب من البنك تفويضاً؛ لا يعمل قبل أن يوافق العضو برقمه السري في تطبيق البنك."""
    data = bank.create_mandate(max_amount=plan.price, interval_days=min(366, max(1, plan.duration_days - 5)),
                               reference=f"gym-member-{member.pk}", description=f"تجديد اشتراك {plan.name}", key=uuid.uuid4())
    return BankMandate.objects.create(member=member, plan=plan, mandate_id=data["id"], qr_payload=data["qr_payload"],
                                      max_amount=plan.price)


def end_mandate(mandate, reason=""):
    """يتوقف هنا فوراً، ثم لدى البنك (وإن تعذّر الوصول إليه يعيد bank_sync المحاولة)."""
    mandate.status, mandate.last_error = "ended", reason or mandate.last_error
    mandate.save(update_fields=["status", "last_error"])
    _cancel_at_bank(mandate)


def _cancel_at_bank(mandate):
    try:
        bank.cancel_mandate(mandate.mandate_id)
    except bank.BankError as e:
        if e.unknown or not bank.enabled():
            return
    mandate.bank_cancelled = True
    mandate.save(update_fields=["bank_cancelled"])


def apply_mandate(data):
    mandate = BankMandate.objects.filter(mandate_id=data.get("id")).first()
    if mandate is None:
        return None
    status = data.get("status")
    if status == "active" and mandate.status == "pending":
        for old in mandate.member.mandates.filter(status="active"):  # تفويض واحد فعّال لكل عضو
            end_mandate(old, "استُبدل بخصم تلقائي جديد.")
        mandate.status, mandate.approved_on = "active", timezone.localdate()
        mandate.save(update_fields=["status", "approved_on"])
    elif status in ("revoked", "expired") and mandate.status != "ended":
        mandate.status, mandate.bank_cancelled = "ended", True
        mandate.save(update_fields=["status", "bank_cancelled"])
    return mandate


def refresh_mandate(mandate):
    return (apply_mandate(bank.get_mandate(mandate.mandate_id)) or mandate) if mandate.status == "pending" else mandate


def renew(mandate):
    """يخصم ثمن التجديد إن حان موعده. يُستدعى كثيراً بأمان: محاولة واحدة في اليوم."""
    today = timezone.localdate()
    charge = mandate.charges.filter(status="pending").first()  # محاولة لم نعرف نتيجتها: نعيدها بالمفتاح نفسه
    if charge is None:
        if mandate.status != "active" or mandate.last_try == today:
            return None
        last = mandate.member.subscriptions.order_by("-end_date").first()
        if last and last.end_date > today:
            return None
        due = max(last.end_date, mandate.approved_on) if last else mandate.approved_on
        if today > due + timedelta(days=GRACE_DAYS):
            end_mandate(mandate, f"توقّف الخصم التلقائي بعد {GRACE_DAYS} أيام من المحاولات. {mandate.last_error}"[:255])
            return None
        charge = BankCharge.objects.create(member=mandate.member, plan=mandate.plan, mandate=mandate, amount=mandate.plan.price)
        mandate.last_try = today
        mandate.save(update_fields=["last_try"])

    try:
        data = bank.charge_mandate(mandate.mandate_id, amount=charge.amount, reference=f"gym-{charge.key.hex[:12]}",
                                   description=f"تجديد اشتراك {charge.plan.name}", key=charge.key)
    except bank.BankError as e:
        mandate.last_error = str(e)[:255]
        mandate.save(update_fields=["last_error"])
        if not e.unknown:
            charge.status, charge.error = "failed", mandate.last_error
            charge.save(update_fields=["status", "error"])
            if e.code == "mandate_inactive" and mandate.status == "active":
                mandate.status, mandate.bank_cancelled = "ended", True
                mandate.save(update_fields=["status", "bank_cancelled"])
        return charge
    BankCharge.objects.filter(pk=charge.pk).update(intent_id=data["id"])
    mandate.last_error = ""
    mandate.save(update_fields=["last_error"])
    return settle(charge.pk, data["amount_minor"])


def sync():
    """كل بضع دقائق: التجديدات المستحقة، وما فاتنا إشعاره، وما لم يُلغَ لدى البنك بعد."""
    done = {"renewed": 0, "failed": 0, "checked": 0}
    if not bank.enabled():
        return done
    recent = timezone.now() - timedelta(days=2)
    checks = [(refresh_charge, c) for c in BankCharge.objects.filter(status="pending", mandate=None, created_at__gte=recent)]
    checks += [(refresh_mandate, m) for m in BankMandate.objects.filter(status="pending", created_at__gte=recent)]
    for refresh, row in checks:
        try:
            refresh(row)
            done["checked"] += 1
        except bank.BankError:
            pass
    for mandate in BankMandate.objects.filter(status="ended", bank_cancelled=False):
        _cancel_at_bank(mandate)
    pending = BankCharge.objects.filter(status="pending").exclude(mandate=None).values("mandate")
    due = BankMandate.objects.filter(status="active") | BankMandate.objects.filter(pk__in=pending)
    for mandate in due.select_related("member", "plan"):
        charge = renew(mandate)
        if charge:
            done["renewed" if charge.status == "succeeded" else "failed"] += 1
    return done
