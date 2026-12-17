"""رموز الدخول والأبواب وجدول الأسبوع.

الرمز موقَّع من الخادم، يعيش 45 ثانية، ويفتح الباب مرة واحدة: صورة شاشة منه لا تنفع أحداً بعد ذلك.
"""
import hashlib
import secrets
from datetime import timedelta

from django.core import signing
from django.db import transaction
from django.utils import timezone

from .models import AccessLog, Attendance, Member

TOKEN_SECONDS = 45
REFRESH_SECONDS = 20
# مسح ثانٍ للعضو نفسه عند الباب نفسه خلال هذه المدة لا يُحسب (وإلا لسُجّل خروجه فور دخوله)
REPEAT_SECONDS = 15

_signer = signing.TimestampSigner(salt="gym.gate")


def make_token(member):
    return _signer.sign(f"{member.pk}-{secrets.token_urlsafe(4)}")


def _deny(door, message, member=None):
    AccessLog.objects.create(door=door, member=member, action="deny", message=message)
    return {"open": False, "action": "deny", "message": message, "member": member.full_name if member else None}


@transaction.atomic
def scan(door, token):
    """يقرأ رمزاً عند باب ويقرر: open=True تعني افتح القفل الآن."""
    token = token.strip()
    now = timezone.now()
    try:
        pk = _signer.unsign(token, max_age=TOKEN_SECONDS).split("-")[0]
    except signing.SignatureExpired:
        return _deny(door, "انتهت صلاحية الرمز، اعرض رمزاً جديداً.")
    except signing.BadSignature:
        return _deny(door, "رمز غير معروف.")
    member = Member.objects.filter(pk=pk).first()
    if member is None:
        return _deny(door, "رمز غير معروف.")

    token_hash = hashlib.sha256(token.encode()).hexdigest()
    used = AccessLog.objects.filter(token_hash=token_hash).exists()
    just_passed = AccessLog.objects.filter(door=door, member=member, at__gte=now - timedelta(seconds=REPEAT_SECONDS)).exclude(action="deny")
    if just_passed.exists():
        return {"open": False, "action": "repeat", "message": "تم تسجيلك قبل لحظات.", "member": member.full_name}
    if used:
        return _deny(door, "هذا الرمز مستخدم، اعرض رمزاً جديداً.", member)

    visit = member.open_attendance
    sub = member.current_subscription
    if door.feature_id is None and visit:  # الخروج مسموح دائماً
        visit.check_out = now
        visit.save(update_fields=["check_out"])
        action, message = "out", f"مع السلامة! بقيت {duration(visit.minutes)}."
    elif sub is None:
        return _deny(door, "لا يوجد اشتراك ساري.", member)
    elif door.feature_id is None:
        Attendance.objects.create(member=member, check_in=now, branch_id=door.branch_id)
        action, message = "in", f"أهلاً وسهلاً! باقٍ من اشتراكك {sub.days_left + 1} يوم."
    elif not member.has_feature(door.feature):
        return _deny(door, f"باقتك ({sub.plan.name}) لا تشمل: {door.feature.name}.", member)
    elif not visit:
        return _deny(door, "سجّل دخولك من الباب الرئيسي أولاً.", member)
    else:
        action, message = "pass", f"تفضّل إلى {door.name}."

    AccessLog.objects.create(door=door, member=member, action=action, message=message, token_hash=token_hash, at=now)
    return {"open": True, "action": action, "message": message, "member": member.full_name}


def duration(minutes):
    hours, rest = divmod(minutes, 60)
    return f"{hours} س {rest} د" if hours else f"{rest} د"


WEEK = ["السبت", "الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة"]


def week_table(member, back=0):
    """أسبوع يبدأ بالسبت: أيام الحضور والساعات في كل يوم. back = كم أسبوعاً للوراء."""
    today = timezone.localdate()
    start = today - timedelta(days=(today.weekday() + 2) % 7 + 7 * back)
    visits = {}
    for a in member.attendances.filter(check_in__date__gte=start, check_in__date__lte=start + timedelta(days=6)).order_by("check_in"):
        visits.setdefault(timezone.localtime(a.check_in).date(), []).append(a)
    days = []
    for i, name in enumerate(WEEK):
        d = start + timedelta(days=i)
        rows = visits.get(d, [])
        minutes = sum(a.minutes for a in rows)
        days.append({"name": name, "date": d, "visits": rows, "minutes": minutes, "text": duration(minutes),
                     "pct": min(100, round(minutes * 100 / 180)), "today": d == today, "future": d > today})
    total = sum(d["minutes"] for d in days)
    return {"days": days, "start": start, "end": start + timedelta(days=6), "total": duration(total),
            "count": sum(1 for d in days if d["visits"]), "older": back + 1, "newer": back - 1, "back": back}
