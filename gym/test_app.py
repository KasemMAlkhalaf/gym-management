"""تطبيق العضو: الباب والأسبوع، الخصائص، ترياق بنك والخصم التلقائي، الكورسات، والصلاحيات."""
import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import access, bank, billing
from .models import (
    AccessLog, Attendance, BankCharge, BankMandate, Course, Door, Exercise, Feature, Member, MemberToken, Payment, Plan, Subscription,
)

BANK = {"TERYAQ_BANK_URL": "http://bank.test", "TERYAQ_BANK_API_KEY": "tbk_1.secret", "TERYAQ_BANK_WEBHOOK_SECRET": "whsec_x"}


class FakeBank:
    """جزء واجهة ترياق بنك الذي يستخدمه النادي، بقواعده: المفتاح المكرر، الحد الأقصى، الرصيد."""

    def __init__(self):
        self.payments, self.mandates, self.by_key = {}, {}, {}
        self.balance, self.down, self.lose_reply = 10 ** 9, False, False

    def __call__(self, method, url, headers, body):
        if self.down:
            raise OSError("down")
        status, payload = self.handle(method, url.split("/merchant-api/")[1].split("/"), headers.get("Idempotency-Key"), body)
        if self.lose_reply:
            raise TimeoutError
        return status, payload if status >= 300 else {"data": payload}

    def error(self, status, code):
        return status, {"error": {"code": code, "message": f"رفض: {code}"}}

    def handle(self, method, path, key, body):
        kind, rest = path[0], path[1:]
        if method == "POST" and key in self.by_key:
            return 201, self.by_key[key]
        if method == "POST" and not rest:
            store, prefix, link = (self.payments, "pi_", "pay") if kind == "payments" else (self.mandates, "mnd_", "mandate")
            row = {"id": f"{prefix}{len(store) + 1}", "status": "requires_payment" if kind == "payments" else "pending", **body}
            row["qr_payload"] = f"teryaqpay://{link}/{row['id']}"
            store[row["id"]] = self.by_key[key] = row
            return 201, row
        row = (self.payments if kind == "payments" else self.mandates)[rest[0]]
        if method == "GET":
            return 200, row
        if rest[1] == "cancel":
            row["status"] = "revoked"
            return 200, row
        if row["status"] != "active":
            return self.error(409, "mandate_inactive")
        if body["amount_minor"] > row["max_amount_minor"]:
            return self.error(422, "mandate_amount_exceeded")
        if body["amount_minor"] > self.balance:
            return self.error(422, "insufficient_funds")
        self.balance -= body["amount_minor"]
        paid = {"id": f"pi_{len(self.payments) + 1}", "status": "succeeded", **body}
        self.payments[paid["id"]] = self.by_key[key] = paid
        return 201, paid


class AppCase(TestCase):
    def setUp(self):
        cache.clear()
        self.today = timezone.localdate()
        self.sauna = Feature.objects.create(name="الساونا")
        self.basic = Plan.objects.create(name="أساسي", duration_days=30, price=150000)
        self.vip = Plan.objects.create(name="VIP", duration_days=30, price=400000)
        self.vip.features.add(self.sauna)
        self.member, self.auth = self.make_member("سارة", "0944000001")
        self.main = Door.objects.create(name="الباب الرئيسي")
        self.sauna_door = Door.objects.create(name="باب الساونا", feature=self.sauna)

    def make_member(self, name, phone):
        user = get_user_model().objects.create_user(phone, password="gym-pass-77")
        member = Member.objects.create(full_name=name, phone=phone, user=user)
        return member, {"HTTP_AUTHORIZATION": f"Bearer {MemberToken.issue(member)}"}

    def get(self, path, auth=None):
        return self.client.get(f"/api/v1/{path}", **(auth or self.auth))

    def post(self, path, body=None, auth=None):
        return self.client.post(f"/api/v1/{path}", json.dumps(body or {}), content_type="application/json", **(self.auth if auth is None else auth))

    def subscribe(self, plan=None, **kw):
        return Subscription.objects.create(member=self.member, plan=plan or self.basic, **kw)

    def scan(self, door, member=None):
        return access.scan(door, access.make_token(member or self.member))

    def later(self, **kw):
        """ينقل ساعة الخادم إلى الأمام."""
        now = timezone.now() + timedelta(**kw)
        return mock.patch("django.utils.timezone.now", return_value=now)


class DoorTests(AppCase):
    def test_scan_opens_once_then_the_next_scan_is_the_exit(self):
        self.subscribe()
        token = access.make_token(self.member)
        r = access.scan(self.main, token)
        self.assertEqual((r["open"], r["action"]), (True, "in"))
        # الرمز نفسه (صورة شاشة عند صديق) أو رمز جديد فوراً: لا يفتح ولا يسجّل خروجاً
        self.assertFalse(access.scan(self.main, token)["open"])
        self.assertEqual(self.scan(self.main)["action"], "repeat")
        self.assertIsNotNone(self.member.open_attendance)
        with self.later(seconds=20):
            self.assertEqual(access.scan(self.main, token)["action"], "deny")
        with self.later(minutes=90):
            r = self.scan(self.main)
            self.assertEqual((r["open"], r["action"]), (True, "out"))
        self.assertEqual(Attendance.objects.get().minutes, 90)

    def test_refused_without_subscription_or_with_a_bad_or_old_code(self):
        self.assertEqual(self.scan(self.main)["message"], "لا يوجد اشتراك ساري.")
        self.subscribe()
        self.assertFalse(access.scan(self.main, f"{self.member.pk}:fake:code")["open"])
        token = access.make_token(self.member)
        with mock.patch("django.core.signing.time.time", return_value=timezone.now().timestamp() + 60):
            self.assertIn("انتهت", access.scan(self.main, token)["message"])
        self.assertFalse(Attendance.objects.exists())
        self.assertEqual(AccessLog.objects.filter(action="deny").count(), 3)

    def test_exit_works_even_if_the_subscription_just_ended(self):
        sub = self.subscribe()
        self.scan(self.main)
        sub.delete()
        with self.later(minutes=5):
            self.assertEqual(self.scan(self.main)["action"], "out")

    def test_sauna_opens_only_for_plans_that_include_it(self):
        sub = self.subscribe()
        self.assertIn("لا تشمل", self.scan(self.sauna_door)["message"])
        sub.delete()
        self.subscribe(self.vip)
        self.assertIn("الباب الرئيسي", self.scan(self.sauna_door)["message"])
        self.scan(self.main)
        self.assertEqual(self.scan(self.sauna_door)["action"], "pass")
        self.assertIsNotNone(self.member.open_attendance)  # باب الساونا لا يسجّل خروجاً

    def test_device_api_needs_the_door_key(self):
        self.subscribe()
        url, body = reverse("door_scan"), {"token": access.make_token(self.member)}
        self.assertEqual(self.client.post(url, body, content_type="application/json").status_code, 401)
        r = self.client.post(url, body, content_type="application/json", HTTP_X_DOOR_KEY=self.main.key)
        self.assertTrue(r.json()["open"])

    def test_the_app_gets_a_code_and_hears_about_the_scan(self):
        self.subscribe()
        last = self.get("home").json()["data"]["last_event"]
        d = self.get("qr?new=1").json()["data"]
        self.assertIsNone(d["event"])
        access.scan(self.main, d["token"])
        self.assertEqual(self.get(f"qr?since={last}").json()["data"]["event"]["action"], "in")
        self.assertIsNotNone(self.get("home").json()["data"]["inside_since"])

    def test_week_starts_saturday_and_sums_hours(self):
        start = access.week_table(self.member, 1)["start"]
        self.assertEqual(start.weekday(), 5)
        noon = timezone.make_aware(timezone.datetime(start.year, start.month, start.day, 12))
        for day, minutes in [(0, 90), (0, 30), (2, 60)]:
            at = noon + timedelta(days=day)
            Attendance.objects.create(member=self.member, check_in=at, check_out=at + timedelta(minutes=minutes))
        Attendance.objects.create(member=self.member, check_in=noon + timedelta(days=4))  # نسي تسجيل الخروج
        w = self.get("home?week=1").json()["data"]["week"]
        self.assertEqual([d["minutes"] for d in w["days"]], [120, 0, 60, 0, 0, 0, 0])
        self.assertEqual((w["total"], w["count"], w["days"][0]["name"]), ("3 س 0 د", 3, "السبت"))
        self.assertFalse(w["days"][4]["visits"][0]["open"])


class AccountTests(AppCase):
    def test_login_logout_and_password(self):
        bad = self.post("login", {"phone": "0944000001", "password": "x"}, auth={})
        self.assertEqual((bad.status_code, bad.json()["error"]["code"]), (401, "invalid_credentials"))
        token = self.post("login", {"phone": "0944000001", "password": "gym-pass-77"}, auth={}).json()["data"]["token"]
        auth = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
        self.assertEqual(self.get("home", auth).json()["data"]["member"]["name"], "سارة")
        self.assertEqual(self.post("password", {"current": "no", "new": "new-pass-88"}, auth).status_code, 422)
        self.assertEqual(self.post("password", {"current": "gym-pass-77", "new": "123"}, auth).json()["error"]["code"], "weak_password")
        self.assertEqual(self.post("password", {"current": "gym-pass-77", "new": "new-pass-88"}, auth).status_code, 200)
        self.assertEqual(self.get("home").status_code, 401)  # الجهاز الآخر خرج
        self.post("logout", {}, auth)
        self.assertEqual(self.get("home", auth).status_code, 401)

    def test_guessing_is_slowed_down(self):
        for _ in range(10):
            self.post("login", {"phone": "0944000001", "password": "x"}, auth={})
        self.assertEqual(self.post("login", {"phone": "0944000001", "password": "gym-pass-77"}, auth={}).status_code, 429)

    def test_staff_accounts_cannot_use_the_app_and_members_cannot_open_staff_pages(self):
        get_user_model().objects.create_user("boss", password="pw", is_staff=True)
        self.assertEqual(self.post("login", {"phone": "boss", "password": "pw"}, auth={}).status_code, 401)
        self.client.force_login(self.member.user)
        for name in ["dashboard", "member_list", "payment_list", "plan_list", "feature_list", "door_list", "gate", "course_list", "checkin"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.assertEqual(self.client.post(reverse("member_account", args=[self.member.pk])).status_code, 403)

    def test_a_member_never_reaches_another_members_rows(self):
        sub = self.subscribe()
        charge = BankCharge.objects.create(member=self.member, plan=self.basic, amount=1)
        mandate = BankMandate.objects.create(member=self.member, plan=self.basic, mandate_id="mnd_a", max_amount=1, status="active")
        _, other = self.make_member("غيرها", "0944000002")
        self.assertEqual(self.get(f"charges/{charge.pk}", other).status_code, 404)
        self.assertEqual(self.get(f"autopay/{mandate.pk}", other).status_code, 404)
        self.assertEqual(self.post(f"autopay/{mandate.pk}/stop", {}, other).status_code, 404)
        self.assertEqual(self.post("pay", {"subscription": sub.pk}, other).status_code, 404)

    def test_deleting_a_member_deletes_the_login_and_a_new_phone_renames_it(self):
        self.member.phone = "0944999999"
        self.member.save()
        self.assertTrue(get_user_model().objects.filter(username="0944999999").exists())
        self.member.delete()
        self.assertFalse(get_user_model().objects.exists())


class StaffTests(AppCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_user("staff", password="pw", is_staff=True))

    def test_new_pages_render_and_the_gate_screen_scans(self):
        course = Course.objects.create(title="قوة")
        Exercise.objects.create(course=course, name="سكوات", steps="قف\nانزل", figure="squat")
        for name in ["feature_list", "feature_add", "door_list", "door_add", "course_list", "course_add", "gate", "plan_add"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertContains(self.client.get(reverse("course_detail", args=[course.pk])), "<animate")
        self.assertEqual(self.client.get(reverse("exercise_add", args=[course.pk])).status_code, 200)
        self.subscribe()
        r = self.client.post(reverse("gate"), {"door": self.main.pk, "token": access.make_token(self.member)})
        self.assertTrue(r.json()["open"])

    def test_staff_choose_plan_features_and_give_an_app_password(self):
        self.client.post(reverse("plan_edit", args=[self.basic.pk]), {
            "name": "أساسي", "duration_days": 30, "price": 150000, "features": [self.sauna.pk], "is_active": "on"})
        self.assertEqual(list(self.basic.features.all()), [self.sauna])
        new = Member.objects.create(full_name="جديد", phone="0944000009")
        page = self.client.post(reverse("member_account", args=[new.pk]), follow=True).content.decode()
        password = page.split("وكلمة المرور ")[1].split()[0]
        self.assertEqual(self.post("login", {"phone": "0944000009", "password": password}, auth={}).status_code, 200)

    def test_teryaq_is_not_a_manual_method_and_used_features_stay(self):
        self.client.post(reverse("payment_add"), {"member": self.member.pk, "amount": 10, "method": "teryaq", "paid_on": self.today})
        self.assertFalse(Payment.objects.exists())
        self.client.post(reverse("feature_delete", args=[self.sauna.pk]))
        self.assertTrue(Feature.objects.filter(pk=self.sauna.pk).exists())


class CourseTests(AppCase):
    def test_courses_open_by_subscription_and_feature(self):
        free = Course.objects.create(title="أساسيات")
        locked = Course.objects.create(title="متقدم", feature=self.sauna)
        Exercise.objects.create(course=free, name="سكوات", steps="قف\n\nانزل", figure="squat")
        self.assertEqual(self.get(f"courses/{free.pk}").status_code, 403)  # بلا اشتراك
        self.subscribe()
        self.assertEqual([c["unlocked"] for c in self.get("courses").json()["data"]], [True, False])
        e = self.get(f"courses/{free.pk}").json()["data"]["exercises"][0]
        self.assertEqual((e["steps"], len(e["figure"]["poses"])), (["قف", "انزل"], 2))
        self.assertEqual(self.get(f"courses/{locked.pk}").json()["error"]["code"], "locked")


@override_settings(**BANK)
class BankTests(AppCase):
    def setUp(self):
        super().setUp()
        self.bank = FakeBank()
        patch = mock.patch.object(bank, "transport", self.bank)
        patch.start()
        self.addCleanup(patch.stop)

    def webhook(self, kind, data, secret="whsec_x"):
        body = json.dumps({"type": kind, "data": data}).encode()
        return self.client.post(reverse("teryaq_webhook"), body, content_type="application/json", HTTP_TERYAQ_SIGNATURE=bank.sign(body, secret))

    def mandate(self, plan=None):
        pk = self.post("autopay", {"plan": (plan or self.basic).pk}).json()["data"]["id"]
        m = BankMandate.objects.get(pk=pk)
        self.bank.mandates[m.mandate_id]["status"] = "active"
        self.webhook("mandate.approved", self.bank.mandates[m.mandate_id])
        m.refresh_from_db()
        return m

    def test_paying_for_a_plan_starts_it_once(self):
        c = self.post("pay", {"plan": self.vip.pk}).json()["data"]
        self.assertEqual((c["status"], c["link"]), ("pending", "teryaqpay://pay/pi_1"))
        intent = self.bank.payments["pi_1"]
        self.assertEqual(intent["amount_minor"], 40_000_000)
        self.assertFalse(Subscription.objects.exists())
        intent["status"] = "succeeded"
        self.assertEqual(self.webhook("payment.succeeded", intent, secret="wrong").status_code, 400)
        self.assertFalse(Subscription.objects.exists())
        self.webhook("payment.succeeded", intent)
        self.webhook("payment.succeeded", intent)
        self.assertEqual(self.get(f"charges/{c['id']}").json()["data"]["status"], "succeeded")
        sub, p = Subscription.objects.get(), Payment.objects.get()
        self.assertEqual((sub.plan, sub.balance, p.method), (self.vip, 0, "teryaq"))

    def test_without_the_webhook_the_app_asks_the_bank(self):
        sub = self.subscribe()
        c = self.post("pay", {"subscription": sub.pk}).json()["data"]
        self.bank.payments["pi_1"]["status"] = "succeeded"
        self.assertEqual(self.get(f"charges/{c['id']}").json()["data"]["status"], "succeeded")
        self.assertEqual((Subscription.objects.count(), sub.balance), (1, 0))  # سداد، لا اشتراك جديد
        self.assertEqual(self.post("pay", {"subscription": sub.pk}).status_code, 409)

    def test_bank_down_is_a_clear_error(self):
        self.bank.down = True
        r = self.post("pay", {"plan": self.vip.pk})
        self.assertEqual((r.status_code, BankCharge.objects.count()), (503, 0))

    def test_autopay_renews_on_the_last_day_only_once(self):
        sub = self.subscribe()
        m = self.mandate()
        self.assertEqual((m.status, self.bank.mandates["mnd_1"]["max_amount_minor"]), ("active", 15_000_000))
        self.assertEqual(billing.sync()["renewed"], 0)  # لم يحن الموعد
        with self.later(days=29):
            self.assertEqual(billing.sync()["renewed"], 1)
            self.assertEqual(billing.sync()["renewed"], 0)
            new = self.member.subscriptions.order_by("-end_date").first()
            self.assertEqual((new.start_date, new.balance), (sub.end_date + timedelta(days=1), 0))
        self.assertEqual(Payment.objects.get().note, "خصم تلقائي — أساسي")

    def test_no_balance_tries_once_a_day_then_gives_up(self):
        self.subscribe(start_date=self.today - timedelta(days=29))
        m = self.mandate()
        self.bank.balance = 0
        self.assertEqual(billing.sync()["failed"], 1)
        self.assertEqual(billing.sync()["failed"], 0)
        self.assertIn("insufficient_funds", self.get("payments").json()["data"]["failed"][0]["error"])
        with self.later(days=2):
            self.bank.balance = 10 ** 9
            self.assertEqual(billing.sync()["renewed"], 1)
            self.assertEqual(self.member.current_subscription.start_date, timezone.localdate())
        with self.later(days=60):
            self.bank.balance = 10 ** 9
            self.assertEqual(billing.sync()["renewed"], 0)  # غاب طويلاً: لا نخصم فجأة
        m.refresh_from_db()
        self.assertEqual((m.status, self.bank.mandates["mnd_1"]["status"]), ("ended", "revoked"))

    def test_a_lost_reply_is_never_charged_twice(self):
        self.subscribe(start_date=self.today - timedelta(days=29))
        self.mandate()
        before = self.bank.balance
        self.bank.lose_reply = True
        billing.sync()
        self.assertEqual((BankCharge.objects.get().status, Payment.objects.count()), ("pending", 0))
        self.bank.lose_reply = False
        self.assertEqual(billing.sync()["renewed"], 1)
        self.assertEqual((before - self.bank.balance, Payment.objects.count(), Subscription.objects.count()), (15_000_000, 1, 2))

    def test_a_higher_price_is_refused_until_the_member_agrees_again(self):
        self.subscribe(start_date=self.today - timedelta(days=29))
        self.mandate()
        Plan.objects.filter(pk=self.basic.pk).update(price=200000)
        billing.sync()
        self.assertEqual((BankCharge.objects.get().status, Payment.objects.count()), ("failed", 0))

    def test_stopping_works_here_even_if_the_bank_is_down(self):
        self.subscribe(start_date=self.today - timedelta(days=29))
        m = self.mandate()
        self.bank.down = True
        self.assertEqual(self.post(f"autopay/{m.pk}/stop").json()["data"]["status"], "ended")
        self.bank.down = False
        billing.sync()
        self.assertEqual((self.bank.mandates["mnd_1"]["status"], Payment.objects.count()), ("revoked", 0))

    def test_stopping_from_the_bank_app_and_replacing(self):
        first = self.mandate()
        second = self.mandate(self.vip)
        first.refresh_from_db()
        self.assertEqual((first.status, self.member.active_mandate), ("ended", second))
        self.webhook("mandate.revoked", self.bank.mandates[second.mandate_id] | {"status": "revoked"})
        self.assertIsNone(self.member.active_mandate)
