"""الفروع والموظفون والصلاحيات، وإنشاء العضو حسابه ونسيان كلمة المرور."""
import json

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import access
from .models import (
    Attendance, Branch, Door, Member, MemberToken, PasswordRequest, Payment, Plan, Staff, Subscription,
)
from .roles import SESSION_KEY


class BranchCase(TestCase):
    def setUp(self):
        cache.clear()
        self.mazzeh = Branch.objects.create(name="المزة", phone="011111")
        self.malki = Branch.objects.create(name="المالكي", phone="011222")
        self.plan = Plan.objects.create(name="شهري", duration_days=30, price=100000)
        self.here = Member.objects.create(full_name="عضو المزة", phone="0944100001", branch=self.mazzeh)
        self.there = Member.objects.create(full_name="عضو المالكي", phone="0944100002", branch=self.malki)

    def staff(self, username, role, branch=None):
        user = get_user_model().objects.create_user(username, password="staff-pass-1", is_staff=True)
        Staff.objects.create(user=user, full_name=username, role=role, branch=branch)
        return user

    def login(self, username, role, branch=None):
        user = self.staff(username, role, branch)
        self.client.force_login(user)
        return user

    def api(self, path, body=None, token=None):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
        if body is None:
            return self.client.get(f"/api/v1/{path}", **headers)
        return self.client.post(f"/api/v1/{path}", json.dumps(body), content_type="application/json", **headers)


class ScopeTests(BranchCase):
    def test_a_branch_manager_sees_only_his_branch(self):
        self.login("sami", Staff.MANAGER, self.mazzeh)
        page = self.client.get(reverse("member_list"))
        self.assertEqual(list(page.context["object_list"]), [self.here])
        for name in ["member_detail", "member_edit", "member_delete"]:
            self.assertEqual(self.client.get(reverse(name, args=[self.there.pk])).status_code, 404, name)
        self.assertEqual(self.client.post(reverse("member_account", args=[self.there.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("subscription_add") + f"?member={self.there.pk}").status_code, 404)
        # لا يستطيع تسجيل دفعة لعضو من فرع آخر ولو أرسل رقمه
        self.client.post(reverse("payment_add"), {"member": self.there.pk, "amount": 5, "method": "cash", "paid_on": timezone.localdate()})
        self.assertFalse(Payment.objects.exists())

    def test_new_members_and_trainers_go_to_the_staff_branch(self):
        self.login("lama", Staff.RECEPTION, self.malki)
        self.client.post(reverse("member_add"), {"full_name": "جديد", "phone": "0944100003", "gender": "M", "joined_on": timezone.localdate()})
        self.assertEqual(Member.objects.get(phone="0944100003").branch, self.malki)

    def test_the_owner_sees_everything_and_can_pick_a_branch(self):
        self.login("boss", Staff.OWNER)
        page = self.client.get(reverse("dashboard"))
        self.assertEqual([r["branch"] for r in page.context["branch_rows"]], [self.mazzeh, self.malki])
        self.assertEqual(self.client.get(reverse("member_list")).context["paginator"].count, 2)
        self.client.post(reverse("branch_pick"), {"branch": self.malki.pk})
        self.assertEqual(list(self.client.get(reverse("member_list")).context["object_list"]), [self.there])
        self.assertNotIn("branch_rows", self.client.get(reverse("dashboard")).context)
        self.client.post(reverse("branch_pick"), {"branch": ""})
        self.assertEqual(self.client.session[SESSION_KEY], None)
        # المالك على «كل الفروع» يختار فرع العضو الجديد
        self.client.post(reverse("member_add"), {"full_name": "ج", "phone": "0944100004", "gender": "M", "joined_on": timezone.localdate(),
                                                 "branch": self.malki.pk})
        self.assertEqual(Member.objects.get(phone="0944100004").branch, self.malki)

    def test_a_non_owner_cannot_pick_another_branch(self):
        self.login("sami", Staff.MANAGER, self.mazzeh)
        self.client.post(reverse("branch_pick"), {"branch": self.malki.pk})
        self.assertEqual(list(self.client.get(reverse("member_list")).context["object_list"]), [self.here])

    def test_staff_without_a_branch_and_old_plain_staff_accounts_see_nothing(self):
        self.login("lost", Staff.RECEPTION, None)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 403)
        self.client.force_login(get_user_model().objects.create_user("plain", password="x", is_staff=True))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 403)

    def test_a_subscription_opens_doors_in_every_branch_and_the_visit_is_where_it_happened(self):
        Subscription.objects.create(member=self.here, plan=self.plan)
        door = Door.objects.create(name="باب المالكي", branch=self.malki)
        self.assertTrue(access.scan(door, access.make_token(self.here))["open"])
        self.assertEqual(Attendance.objects.get().branch, self.malki)

    def test_reception_checks_in_a_visitor_from_another_branch_here(self):
        self.login("lama", Staff.RECEPTION, self.mazzeh)
        Subscription.objects.create(member=self.there, plan=self.plan)
        self.client.post(reverse("checkin"), {"query": self.there.phone})
        self.assertEqual(Attendance.objects.get().branch, self.mazzeh)

    def test_doors_of_another_branch_cannot_be_scanned_from_here(self):
        self.login("lama", Staff.RECEPTION, self.mazzeh)
        door = Door.objects.create(name="باب المالكي", branch=self.malki)
        r = self.client.post(reverse("gate"), {"door": door.pk, "token": access.make_token(self.here)})
        self.assertEqual(r.status_code, 404)


class RoleTests(BranchCase):
    def test_reception_does_the_desk_work_only(self):
        self.login("lama", Staff.RECEPTION, self.mazzeh)
        for name in ["dashboard", "checkin", "member_list", "member_add", "subscription_add", "payment_add", "gate", "class_list", "plan_list"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        for name in ["payment_list", "staff_list", "staff_add", "branch_list", "door_list", "plan_add", "trainer_add", "class_add"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.assertEqual(self.client.get(reverse("member_delete", args=[self.here.pk])).status_code, 403)
        sub = Subscription.objects.create(member=self.here, plan=self.plan)
        pay = Payment.objects.create(member=self.here, subscription=sub, amount=10)
        self.assertEqual(self.client.post(reverse("payment_delete", args=[pay.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("subscription_delete", args=[sub.pk])).status_code, 403)
        page = self.client.get(reverse("dashboard")).content.decode()
        self.assertNotIn("إيرادات هذا الشهر", page)

    def test_a_floor_manager_runs_the_floor_but_not_money_or_people(self):
        self.login("hadi", Staff.FLOOR, self.mazzeh)
        for name in ["payment_list", "class_add", "course_add"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        for name in ["staff_list", "trainer_add", "door_add", "plan_add"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.assertEqual(self.client.get(reverse("member_delete", args=[self.here.pk])).status_code, 403)

    def test_payments_remember_who_took_them(self):
        user = self.login("lama", Staff.RECEPTION, self.mazzeh)
        self.client.post(reverse("subscription_add"), {"member": self.here.pk, "plan": self.plan.pk, "start_date": timezone.localdate(),
                                                       "paid_now": "", "method": "cash"})
        self.assertEqual(Payment.objects.get().created_by, user)


class StaffManagementTests(BranchCase):
    def test_the_owner_adds_a_manager_who_then_signs_in(self):
        self.login("boss", Staff.OWNER)
        page = self.client.post(reverse("staff_add"), {"full_name": "جود", "username": "jood", "role": Staff.MANAGER,
                                                      "branch": self.malki.pk}, follow=True).content.decode()
        password = page.split("وكلمة المرور ")[1].split()[0]
        staff = Staff.objects.get(user__username="jood")
        self.assertEqual((staff.role, staff.branch), (Staff.MANAGER, self.malki))
        self.client.logout()
        self.assertTrue(self.client.login(username="jood", password=password))
        self.assertEqual(list(self.client.get(reverse("member_list")).context["object_list"]), [self.there])

    def test_a_manager_needs_a_branch_unless_owner(self):
        self.login("boss", Staff.OWNER)
        r = self.client.post(reverse("staff_add"), {"full_name": "x", "username": "nobranch", "role": Staff.RECEPTION})
        self.assertFalse(Staff.objects.filter(user__username="nobranch").exists())
        self.assertContains(r, "اختر فرع الموظف")

    def test_a_manager_adds_only_lower_roles_in_his_branch_and_cannot_touch_others(self):
        self.login("sami", Staff.MANAGER, self.mazzeh)
        self.client.post(reverse("staff_add"), {"full_name": "مدير آخر", "username": "other", "role": Staff.MANAGER})
        self.assertFalse(Staff.objects.filter(user__username="other").exists())
        self.client.post(reverse("staff_add"), {"full_name": "لمى", "username": "lama", "role": Staff.RECEPTION, "branch": self.malki.pk})
        self.assertEqual(Staff.objects.get(user__username="lama").branch, self.mazzeh)
        boss = self.staff("boss", Staff.OWNER).staff
        far = self.staff("far", Staff.RECEPTION, self.malki).staff
        peer = self.staff("peer", Staff.MANAGER, self.mazzeh).staff
        for target in (boss, far, peer):
            self.assertEqual(self.client.get(reverse("staff_edit", args=[target.pk])).status_code, 404)
            self.assertEqual(self.client.post(reverse("staff_account", args=[target.pk])).status_code, 404)

    def test_disabling_staff_and_new_passwords(self):
        self.login("boss", Staff.OWNER)
        lama = self.staff("lama", Staff.RECEPTION, self.mazzeh)
        self.client.post(reverse("staff_account", args=[lama.staff.pk]), {"action": "disable"})
        lama.refresh_from_db()
        self.assertFalse(lama.is_active)
        page = self.client.post(reverse("staff_account", args=[lama.staff.pk]), {"action": "password"}, follow=True).content.decode()
        self.assertIn("الجديدة:", page)

    def test_the_owner_cannot_lock_himself_out(self):
        me = self.login("boss", Staff.OWNER)
        self.client.post(reverse("staff_account", args=[me.staff.pk]), {"action": "disable"})
        self.client.post(reverse("staff_edit", args=[me.staff.pk]), {"full_name": "boss", "username": "boss", "role": Staff.RECEPTION,
                                                                    "branch": self.mazzeh.pk})
        me.refresh_from_db()
        self.assertTrue(me.is_active)
        self.assertEqual(me.staff.role, Staff.OWNER)

    def test_branches_are_the_owners(self):
        self.login("boss", Staff.OWNER)
        self.client.post(reverse("branch_add"), {"name": "جرمانا", "is_active": "on"})
        self.assertTrue(Branch.objects.filter(name="جرمانا").exists())
        for name in ["branch_list", "staff_list", "plan_add", "feature_add"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)


class SignupTests(BranchCase):
    def test_a_new_member_signs_up_from_the_app(self):
        self.assertEqual([b["name"] for b in self.api("branches").json()["data"]], ["المزة", "المالكي"])
        r = self.api("register", {"name": "  هبة   الخطيب ", "phone": "+963 944 100 009", "password": "strong-pass-5", "branch": self.malki.pk})
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()["data"]
        self.assertEqual((data["member"]["name"], data["member"]["phone"], data["member"]["branch"]), ("هبة الخطيب", "0944100009", "المالكي"))
        member = Member.objects.get(phone="0944100009")
        self.assertEqual((member.source, member.branch), ("app", self.malki))
        self.assertEqual(self.api("home", token=data["token"]).status_code, 200)
        self.assertEqual(self.api("login", {"phone": "0944100009", "password": "strong-pass-5"}).status_code, 200)
        self.assertIsNone(member.current_subscription)  # يشترك من التطبيق أو من الاستقبال

    def test_a_number_already_at_the_gym_is_never_taken_over(self):
        r = self.api("register", {"name": "منتحل", "phone": self.here.phone, "password": "strong-pass-5", "branch": self.mazzeh.pk})
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "phone_taken"))
        self.here.refresh_from_db()
        self.assertIsNone(self.here.user)

    def test_bad_input(self):
        cases = [
            ({"name": "هبة", "phone": "12345", "password": "strong-pass-5", "branch": self.mazzeh.pk}, "bad_phone"),
            ({"name": "", "phone": "0944100010", "password": "strong-pass-5", "branch": self.mazzeh.pk}, "bad_name"),
            ({"name": "هبة", "phone": "0944100010", "password": "12345678", "branch": self.mazzeh.pk}, "weak_password"),
            ({"name": "هبة", "phone": "0944100010", "password": "strong-pass-5"}, "bad_branch"),
        ]
        for body, code in cases:
            self.assertEqual(self.api("register", body).json()["error"]["code"], code, body)
        self.assertFalse(Member.objects.filter(phone="0944100010").exists())

    def test_with_one_branch_it_is_chosen_for_you(self):
        self.malki.is_active = False
        self.malki.save()
        r = self.api("register", {"name": "هبة", "phone": "0944100011", "password": "strong-pass-5"})
        self.assertEqual(r.json()["data"]["member"]["branch"], "المزة")

    def test_signups_are_slowed_down(self):
        for i in range(10):
            self.api("register", {"name": "x", "phone": "1"})
        self.assertEqual(self.api("register", {"name": "هبة", "phone": "0944100012", "password": "strong-pass-5"}).status_code, 429)


class ForgotTests(BranchCase):
    def setUp(self):
        super().setUp()
        self.here.user = get_user_model().objects.create_user(self.here.phone, password="old-pass-77")
        self.here.save()
        self.token = MemberToken.issue(self.here)

    def test_forgot_password_reaches_the_branch_and_a_new_password_ends_it(self):
        first = self.api("forgot", {"phone": self.here.phone}).json()["data"]
        unknown = self.api("forgot", {"phone": "0944999888"}).json()["data"]
        self.assertEqual(first["message"], unknown["message"])  # لا يكشف إن كان الرقم مسجّلاً
        self.api("forgot", {"phone": self.here.phone})
        self.assertEqual(PasswordRequest.objects.count(), 1)

        self.login("other", Staff.RECEPTION, self.malki)
        self.assertEqual(list(self.client.get(reverse("dashboard")).context["password_requests"]), [])
        self.login("lama", Staff.RECEPTION, self.mazzeh)
        self.assertEqual(len(self.client.get(reverse("dashboard")).context["password_requests"]), 1)
        self.assertContains(self.client.get(reverse("member_detail", args=[self.here.pk])), "طلب كلمة مرور جديدة")

        page = self.client.post(reverse("member_account", args=[self.here.pk]), {"action": "password"}, follow=True).content.decode()
        password = page.split("وكلمة المرور ")[1].split()[0]
        self.assertIsNotNone(PasswordRequest.objects.get().handled_at)
        self.assertEqual(self.api("home", token=self.token).status_code, 401)  # الجلسات القديمة خرجت
        self.assertEqual(self.api("login", {"phone": self.here.phone, "password": password}).status_code, 200)

    def test_staff_can_stop_an_app_account(self):
        self.login("lama", Staff.RECEPTION, self.mazzeh)
        self.client.post(reverse("member_account", args=[self.here.pk]), {"action": "disable"})
        self.assertEqual(self.api("home", token=self.token).status_code, 401)
        self.assertEqual(self.api("login", {"phone": self.here.phone, "password": "old-pass-77"}).status_code, 401)
        self.client.post(reverse("member_account", args=[self.here.pk]), {"action": "enable"})
        self.assertEqual(self.api("login", {"phone": self.here.phone, "password": "old-pass-77"}).status_code, 200)

    def test_the_member_page_shows_the_account_but_never_a_password(self):
        self.login("lama", Staff.RECEPTION, self.mazzeh)
        page = self.client.get(reverse("member_detail", args=[self.here.pk]))
        self.assertContains(page, "آخر دخول للتطبيق")
        self.assertNotContains(page, "old-pass-77")
        self.assertNotContains(page, self.here.user.password)
