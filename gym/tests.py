from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Attendance, Branch, Member, Payment, Plan, Staff, Subscription


class GymTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="الفرع")
        self.user = get_user_model().objects.create_user("staff", password="pw", is_staff=True)
        Staff.objects.create(user=self.user, full_name="مدير", role=Staff.MANAGER, branch=self.branch)
        self.client.login(username="staff", password="pw")
        self.plan = Plan.objects.create(name="شهري", duration_days=30, price=100)
        self.member = Member.objects.create(full_name="أحمد", phone="0911111111", branch=self.branch)

    def test_subscription_defaults(self):
        today = timezone.localdate()
        s = Subscription.objects.create(member=self.member, plan=self.plan, start_date=today)
        self.assertEqual(s.end_date, today + timedelta(days=29))
        self.assertEqual(s.price, 100)
        self.assertTrue(self.member.is_active)

    def test_subscribe_creates_payment(self):
        r = self.client.post(reverse("subscription_add"), {
            "member": self.member.pk, "plan": self.plan.pk,
            "start_date": timezone.localdate().isoformat(), "paid_now": "40", "method": "cash",
        })
        self.assertRedirects(r, reverse("member_detail", args=[self.member.pk]))
        sub = self.member.subscriptions.get()
        self.assertEqual(sub.balance, 60)
        self.assertEqual(Payment.objects.get().amount, 40)

    def test_renewal_starts_after_current(self):
        s = Subscription.objects.create(member=self.member, plan=self.plan)
        r = self.client.get(reverse("subscription_add") + f"?member={self.member.pk}")
        self.assertEqual(r.context["form"].initial["start_date"], s.end_date + timedelta(days=1))

    def test_checkin_and_no_duplicate(self):
        self.client.post(reverse("checkin"), {"query": "0911111111"})
        self.client.post(reverse("checkin"), {"query": str(self.member.pk)})
        self.assertEqual(Attendance.objects.count(), 1)
        att = Attendance.objects.get()
        self.client.post(reverse("checkout", args=[att.pk]))
        att.refresh_from_db()
        self.assertIsNotNone(att.check_out)

    def test_all_pages_render(self):
        Subscription.objects.create(member=self.member, plan=self.plan)
        for name in ["dashboard", "member_list", "member_add", "plan_list", "trainer_list", "staff_list", "staff_add",
                     "trainer_add", "subscription_list", "subscription_add", "payment_list", "payment_add",
                     "checkin", "attendance_list", "class_list", "class_add"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("member_detail", args=[self.member.pk])).status_code, 200)

    def test_login_required(self):
        self.client.logout()
        r = self.client.get(reverse("dashboard"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r.url)
