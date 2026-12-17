"""واجهة تطبيق العضو (JSON) تحت /api/v1، وباب الدخول، وإشعارات ترياق بنك.

الرد: {"data": ...} أو {"error": {"code", "message"}}. الدخول برمز Bearer، وكل شيء يُقرأ من
request.member أي صاحب الرمز نفسه.
"""
import json
import re
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from . import access, bank, billing
from .models import Branch, Course, Door, Member, MemberToken, PasswordRequest, Plan


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def error(status, code, message):
    return JsonResponse({"error": {"code": code, "message": message}}, status=status)


def endpoint(*methods, auth=True):
    def wrap(view):
        @csrf_exempt
        @wraps(view)
        def inner(request, *args, **kwargs):
            if request.method not in methods:
                return error(405, "method_not_allowed", "طلب غير مدعوم.")
            try:
                if auth:
                    raw = request.headers.get("Authorization", "").removeprefix("Bearer ")
                    request.token = MemberToken.find(raw)
                    if request.token is None:
                        raise ApiError(401, "unauthenticated", "يجب تسجيل الدخول.")
                    request.member = request.token.member
                request.json = {}
                if request.method == "POST" and request.body:
                    try:
                        request.json = json.loads(request.body)
                    except ValueError:
                        request.json = None
                    if not isinstance(request.json, dict):
                        raise ApiError(400, "bad_request", "طلب غير صحيح.")
                response = JsonResponse({"data": view(request, *args, **kwargs)})
            except ApiError as e:
                return error(e.status, e.code, e.message)
            except bank.BankError as e:
                return error(503 if e.unknown else 422, e.code or "bank_error", str(e))
            response["Cache-Control"] = "no-store"
            return response
        return inner
    return wrap


def find(queryset, pk):
    try:
        row = queryset.filter(pk=pk).first()
    except (TypeError, ValueError):
        row = None
    if row is None:
        raise ApiError(404, "not_found", "العنصر المطلوب غير موجود.")
    return row


# ---------------------------------------------------------------- ما يراه التطبيق
def feature_json(f):
    return {"id": f.pk, "name": f.name, "icon": f.icon, "description": f.description}


def plan_json(p):
    return {"id": p.pk, "name": p.name, "days": p.duration_days, "price": int(p.price), "description": p.description,
            "features": [feature_json(f) for f in p.features.all()]}


def subscription_json(s):
    return s and {"id": s.pk, "plan": plan_json(s.plan), "start": s.start_date, "end": s.end_date, "current": s.is_current,
                  "days_left": max(0, s.days_left + 1), "price": int(s.price), "balance": int(max(0, s.balance))}


def mandate_json(m):
    return m and {"id": m.pk, "kind": "mandate", "plan": m.plan.name, "amount": int(m.max_amount), "status": m.status,
                  "status_label": m.get_status_display(), "link": m.qr_payload, "error": m.last_error}


def charge_json(c):
    return {"id": c.pk, "kind": "charge", "plan": c.plan.name, "amount": int(c.amount), "status": c.status,
            "status_label": c.get_status_display(), "link": c.qr_payload, "error": c.error,
            "end": c.subscription.end_date if c.status == "succeeded" and c.subscription else None}


def member_json(m):
    return {"id": m.pk, "name": m.full_name, "phone": m.phone, "branch": m.branch.name if m.branch_id else None}


def branch_json(b):
    return {"id": b.pk, "name": b.name, "address": b.address, "phone": b.phone}


def normalize_phone(raw):
    """09XXXXXXXX. يقبل +963 و 00963 والمسافات."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if digits.startswith("00963"):
        digits = "0" + digits[5:]
    elif digits.startswith("963"):
        digits = "0" + digits[3:]
    elif digits.startswith("9") and len(digits) == 9:
        digits = "0" + digits
    return digits if re.fullmatch(r"09\d{8}", digits) else None


def client_ip(request):
    return (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR", ""))[:64]


def slow_down(key, limit, seconds, message="محاولات كثيرة. حاول بعد قليل."):
    cache.add(key, 0, seconds)
    if cache.incr(key) > limit:
        raise ApiError(429, "too_many_attempts", message)


# ---------------------------------------------------------------- الدخول وإنشاء الحساب
@endpoint("GET", auth=False)
def branches(request):
    return [branch_json(b) for b in Branch.objects.filter(is_active=True)]


@endpoint("POST", auth=False)
def register(request):
    """عضو جديد ينشئ حسابه بنفسه. رقم مسجّل في النادي من قبل لا يُربط من هنا (وإلا لأخذ أي أحد حساب غيره):
    صاحبه يطلب كلمة المرور من الاستقبال أو من «نسيت كلمة المرور»."""
    slow_down(f"gym-register:{client_ip(request)}", 10, 3600)
    data = request.json
    name = " ".join(str(data.get("name", "")).split())
    phone = normalize_phone(data.get("phone"))
    password = str(data.get("password", ""))
    if not 3 <= len(name) <= 150:
        raise ApiError(422, "bad_name", "اكتب اسمك الكامل.")
    if phone is None:
        raise ApiError(422, "bad_phone", "اكتب رقم موبايل سوري صحيح، مثل 0991234567.")
    active = Branch.objects.filter(is_active=True)
    branch = active.filter(pk=data.get("branch")).first() if str(data.get("branch", "")).isdigit() else None
    if branch is None:
        if active.count() != 1:
            raise ApiError(422, "bad_branch", "اختر الفرع الأقرب لك.")
        branch = active.first()
    User = get_user_model()
    if Member.objects.filter(phone=phone).exists() or User.objects.filter(username=phone).exists():
        raise ApiError(409, "phone_taken", "هذا الرقم مسجّل في النادي. سجّل الدخول، أو اختر «نسيت كلمة المرور».")
    try:
        validate_password(password, User(username=phone))
    except ValidationError as e:
        raise ApiError(422, "weak_password", " ".join(e.messages))
    try:
        with transaction.atomic():
            user = User.objects.create_user(phone, password=password)
            member = Member.objects.create(user=user, full_name=name, phone=phone, branch=branch, source="app")
    except IntegrityError:
        raise ApiError(409, "phone_taken", "هذا الرقم مسجّل في النادي. سجّل الدخول، أو اختر «نسيت كلمة المرور».")
    return {"token": MemberToken.issue(member), "member": member_json(member)}


@endpoint("POST", auth=False)
def forgot(request):
    """يسجّل طلباً يراه موظفو فرع العضو فيعطونه كلمة جديدة. الرد نفسه سواء كان الرقم مسجّلاً أم لا."""
    slow_down(f"gym-forgot:{client_ip(request)}", 10, 3600)
    phone = normalize_phone(request.json.get("phone"))
    if phone is None:
        raise ApiError(422, "bad_phone", "اكتب رقم موبايل سوري صحيح، مثل 0991234567.")
    member = Member.objects.filter(phone=phone, user__isnull=False).first()
    if member and not member.password_requests.filter(handled_at__isnull=True).exists():
        try:
            PasswordRequest.objects.create(member=member)
        except IntegrityError:
            pass  # طلبان معاً: يكفي واحد
    return {
        "message": "وصل طلبك. إذا كان الرقم مسجّلاً، سيعطيك استقبال فرعك كلمة مرور جديدة: زرهم أو اتصل بهم.",
        "branches": [branch_json(b) for b in Branch.objects.filter(is_active=True)],
    }


@endpoint("POST", auth=False)
def login(request):
    phone, password = str(request.json.get("phone", "")).strip(), str(request.json.get("password", ""))
    key = f"gym-login:{phone[:40]}"
    cache.add(key, 0, 300)
    if cache.incr(key) > 10:
        raise ApiError(429, "too_many_attempts", "محاولات كثيرة. انتظر خمس دقائق.")
    user = authenticate(request, username=normalize_phone(phone) or phone, password=password)
    member = getattr(user, "member", None)
    if member is None:
        raise ApiError(401, "invalid_credentials", "رقم الهاتف أو كلمة المرور غير صحيحة.")
    cache.delete(key)
    return {"token": MemberToken.issue(member), "member": member_json(member)}


@endpoint("POST")
def logout(request):
    request.token.delete()
    return {}


@endpoint("POST")
def password(request):
    user, new = request.member.user, str(request.json.get("new", ""))
    if not user.check_password(str(request.json.get("current", ""))):
        raise ApiError(422, "wrong_password", "كلمة المرور الحالية غير صحيحة.")
    try:
        validate_password(new, user)
    except ValidationError as e:
        raise ApiError(422, "weak_password", " ".join(e.messages))
    user.set_password(new)
    user.save(update_fields=["password"])
    request.member.tokens.exclude(pk=request.token.pk).delete()  # الأجهزة الأخرى تسجّل الدخول من جديد
    return {}


# ---------------------------------------------------------------- الرئيسية ورمز الباب
@endpoint("GET")
def home(request):
    m = request.member
    try:
        back = min(52, max(0, int(request.GET.get("week", 0))))
    except ValueError:
        back = 0
    week = access.week_table(m, back)
    visit, last = m.open_attendance, m.access_logs.first()

    def t(at):
        return at and timezone.localtime(at).strftime("%H:%M")

    return {
        "member": member_json(m),
        "subscription": subscription_json(m.current_subscription),
        "inside_since": t(visit.check_in) if visit else None,
        "last_event": last.pk if last else 0,
        "week": {**{k: week[k] for k in ("start", "end", "total", "count", "back")}, "days": [
            {**{k: d[k] for k in ("name", "date", "minutes", "text", "today", "future")},
             "visits": [{"in": t(a.check_in), "out": t(a.check_out), "open": a.is_open} for a in d["visits"]]}
            for d in week["days"]]},
    }


@endpoint("GET")
def qr(request):
    """new=1: رمز جديد. since: هل مُسح رمزي منذ آخر حركة أعرفها؟"""
    try:
        since = int(request.GET.get("since", 0))
    except ValueError:
        since = 0
    log = request.member.access_logs.select_related("door").filter(pk__gt=since).first()
    return {
        "event": log and {"id": log.pk, "granted": log.granted, "action": log.action, "door": log.door.name, "message": log.message},
        "token": access.make_token(request.member) if request.GET.get("new") else None,
        "refresh_seconds": access.REFRESH_SECONDS,
    }


# ---------------------------------------------------------------- الاشتراك والدفعات
@endpoint("GET")
def subscription(request):
    m = request.member
    return {
        "current": subscription_json(m.current_subscription),
        "history": [subscription_json(s) for s in m.subscriptions.select_related("plan").prefetch_related("plan__features", "payments")],
        "plans": [plan_json(p) for p in Plan.objects.filter(is_active=True).prefetch_related("features").order_by("price")],
        "next_start": m.next_start_date,
        "bank_enabled": bank.enabled(),
    }


@endpoint("GET")
def payments(request):
    m = request.member
    rows = m.payments.select_related("subscription__plan")
    stopped = m.mandates.filter(status="ended").exclude(last_error="").first()
    return {
        "payments": [{"id": p.pk, "date": p.paid_on, "amount": int(p.amount), "method": p.method, "method_label": p.get_method_display(),
                      "plan": p.subscription.plan.name if p.subscription else None, "note": p.note} for p in rows],
        "total": int(sum(p.amount for p in rows)),
        "mandate": mandate_json(m.active_mandate),
        "stopped": mandate_json(stopped),
        "failed": [{"date": timezone.localtime(c.created_at).date(), "amount": int(c.amount), "error": c.error}
                   for c in m.bank_charges.filter(status="failed")[:5]],
        "bank_enabled": bank.enabled(),
    }


@endpoint("POST")
def pay(request):
    """plan: اشتراك جديد أو تجديد. subscription: سداد المتبقي عليه."""
    m = request.member
    if request.json.get("subscription"):
        sub = find(m.subscriptions, request.json["subscription"])
        if sub.balance <= 0:
            raise ApiError(409, "already_paid", "هذا الاشتراك مدفوع بالكامل.")
        return charge_json(billing.start_payment(m, subscription=sub))
    return charge_json(billing.start_payment(m, plan=find(Plan.objects.filter(is_active=True), request.json.get("plan"))))


def _refreshed(refresh, row):
    try:
        return refresh(row)
    except bank.BankError:
        return row  # البنك لا يجيب الآن؛ التطبيق يسأل مجدداً


@endpoint("GET")
def charge(request, pk):
    return charge_json(_refreshed(billing.refresh_charge, find(request.member.bank_charges.select_related("plan", "subscription"), pk)))


@endpoint("POST")
def autopay(request):
    plan = find(Plan.objects.filter(is_active=True, price__gt=0), request.json.get("plan"))
    return mandate_json(billing.start_mandate(request.member, plan))


@endpoint("GET")
def mandate(request, pk):
    return mandate_json(_refreshed(billing.refresh_mandate, find(request.member.mandates.select_related("plan"), pk)))


@endpoint("POST")
def autopay_stop(request, pk):
    row = find(request.member.mandates, pk)
    if row.status != "ended":
        billing.end_mandate(row)
    return mandate_json(row)


# ---------------------------------------------------------------- الكورسات
def _course_json(c, member):
    return {"id": c.pk, "title": c.title, "description": c.description, "level": c.get_level_display(),
            "trainer": c.trainer.full_name if c.trainer else None, "unlocked": member.has_feature(c.feature),
            "needs": c.feature.name if c.feature else None, "count": len(c.exercises.all())}


@endpoint("GET")
def courses(request):
    rows = Course.objects.filter(is_active=True).select_related("feature", "trainer").prefetch_related("exercises")
    return [_course_json(c, request.member) for c in rows]


@endpoint("GET")
def course(request, pk):
    c = find(Course.objects.filter(is_active=True).select_related("feature", "trainer").prefetch_related("exercises"), pk)
    if not request.member.has_feature(c.feature):
        raise ApiError(403, "locked", f"يحتاج هذا الكورس باقة فيها: {c.feature.name}." if c.feature else "يحتاج هذا الكورس اشتراكاً سارياً.")
    return _course_json(c, request.member) | {"exercises": [{
        "id": e.pk, "name": e.name, "muscles": e.muscles, "equipment": e.equipment, "sets": e.sets, "reps": e.reps,
        "rest": e.rest_seconds, "steps": e.step_list, "mistakes": e.mistake_list, "breathing": e.breathing,
        "video": e.video_url, "figure": e.figure_frames,
    } for e in c.exercises.all()]}


# ---------------------------------------------------------------- أجهزة وخدمات
@csrf_exempt
def door_scan(request):
    """لقارئ QR مع لوحة تحكم (مثل ESP32): ترويسة X-Door-Key و {"token": ...}. open=true تعني افتح القفل."""
    if request.method != "POST":
        return JsonResponse({"open": False, "message": "طلب غير مدعوم."}, status=405)
    door = Door.objects.filter(key=request.headers.get("X-Door-Key", ""), is_active=True).first()
    if door is None:
        return JsonResponse({"open": False, "message": "مفتاح جهاز غير صالح."}, status=401)
    try:
        token = str(json.loads(request.body)["token"])
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"open": False, "message": "طلب غير صحيح."}, status=400)
    return JsonResponse(access.scan(door, token))


@csrf_exempt
def teryaq_webhook(request):
    if request.method != "POST" or not bank.verify_signature(
            request.headers.get("Teryaq-Signature"), request.body, settings.TERYAQ_BANK_WEBHOOK_SECRET):
        return JsonResponse({"ok": False}, status=400)
    event = json.loads(request.body)
    kind = event.get("type", "")
    if kind.startswith("payment."):
        billing.apply_payment(event["data"])
    elif kind.startswith("mandate."):
        billing.apply_mandate(event["data"])
    return JsonResponse({"ok": True})
