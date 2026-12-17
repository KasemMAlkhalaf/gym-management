import random
import secrets
import sys
from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from gym.demo_courses import COURSES, FEATURES
from gym.models import (
    Attendance, Branch, Course, Door, Exercise, Feature, GymClass, Member, PasswordRequest, Payment, Plan, Staff, Subscription,
    Trainer,
)

STAFF_PASSWORD = "staff12345"
# اسم المستخدم، الاسم، الصلاحية، رقم الفرع (0 = الأول)
STAFF = [
    ("manager", "مدير فرع المزة - سامي", Staff.MANAGER, 0),
    ("floor", "مدير الصالة - هادي", Staff.FLOOR, 0),
    ("reception", "الاستقبال - لمى", Staff.RECEPTION, 0),
    ("manager2", "مدير فرع المالكي - جود", Staff.MANAGER, 1),
    ("reception2", "الاستقبال - كنان", Staff.RECEPTION, 1),
]

FIRST = ["أحمد", "محمد", "خالد", "عمر", "يوسف", "سامر", "رامي", "لؤي", "سارة", "ليلى", "نور", "هبة", "ريم", "مازن", "طارق", "باسل"]
LAST = ["الحلبي", "الشامي", "العلي", "الأحمد", "الخطيب", "النجار", "الحسن", "السيد", "الزعبي", "المصري"]


class Command(BaseCommand):
    help = "تعبئة قاعدة البيانات ببيانات تجريبية: فرعان، admin/admin123 مالكاً، وموظف لكل صلاحية"

    def handle(self, *args, **opts):
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # طرفية ويندوز
        User = get_user_model()
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "", "admin123")
            self.stdout.write("تم إنشاء المستخدم admin / admin123")

        self.branches()
        self.members()
        self.app_content()
        self.staff()

    def branches(self):
        if not Branch.objects.exists():
            Branch.objects.create(name="فرع المزة", address="دمشق - المزة، شارع الجلاء", phone="0112345601")
            Branch.objects.create(name="فرع المالكي", address="دمشق - المالكي، شارع عبد المنعم رياض", phone="0112345602")
        self.b = list(Branch.objects.order_by("id")[:2])
        if len(self.b) == 1:
            self.b.append(self.b[0])

    def staff(self):
        User = get_user_model()
        admin = User.objects.filter(username="admin").first()
        if admin and not Staff.objects.filter(user=admin).exists():
            Staff.objects.create(user=admin, full_name="مالك النادي", role=Staff.OWNER)
        added = False
        for username, name, role, i in STAFF:
            if not User.objects.filter(username=username).exists():
                user = User.objects.create_user(username, password=STAFF_PASSWORD, is_staff=True)
                Staff.objects.create(user=user, full_name=name, role=role, branch=self.b[i], phone=f"09440000{len(username):02d}")
                added = True
        if added:
            self.stdout.write(f"الموظفون (كلمة المرور {STAFF_PASSWORD}): " + "، ".join(u for u, *_ in STAFF))

    def members(self):
        if Member.objects.exists():
            self.stdout.write(self.style.WARNING("توجد بيانات مسبقاً، لن تتم إضافة بيانات تجريبية."))
            return

        random.seed(7)
        today = timezone.localdate()

        plans = [
            Plan.objects.create(name="شهري", duration_days=30, price=150000, description="دخول غير محدود لمدة شهر"),
            Plan.objects.create(name="ربع سنوي", duration_days=90, price=400000, description="3 أشهر بسعر مخفّض"),
            Plan.objects.create(name="نصف سنوي", duration_days=180, price=750000, description="6 أشهر + جلسة تقييم"),
            Plan.objects.create(name="سنوي", duration_days=365, price=1400000, description="أفضل قيمة"),
        ]
        trainers = [
            Trainer.objects.create(full_name="كابتن وسيم", phone="0933000001", specialty="كمال أجسام", salary=2500000, branch=self.b[0]),
            Trainer.objects.create(full_name="كابتن رنا", phone="0933000002", specialty="لياقة ويوغا", salary=2200000, branch=self.b[0]),
            Trainer.objects.create(full_name="كابتن فادي", phone="0933000003", specialty="كروس فِت", salary=2300000, branch=self.b[1]),
        ]

        members = []
        for i in range(30):
            first = FIRST[i % len(FIRST)]
            branch = self.b[1] if i % 3 == 2 else self.b[0]
            m = Member.objects.create(
                branch=branch,
                full_name=f"{first} {random.choice(LAST)}",
                phone=f"09{random.randint(30, 99)}{random.randint(100000, 999999)}",
                gender="F" if first in ("سارة", "ليلى", "نور", "هبة", "ريم") else "M",
                weight=random.randint(55, 105), height=random.randint(155, 195),
                trainer=random.choice([t for t in trainers if t.branch_id == branch.pk] + [None]),
                joined_on=today - timedelta(days=random.randint(5, 200)),
            )
            members.append(m)
            plan = random.choice(plans)
            if i % 5 == 0:    # منتهي الاشتراك
                start = today - timedelta(days=plan.duration_days + random.randint(3, 40))
            elif i % 5 == 1:  # ينتهي خلال أسبوع
                start = today - timedelta(days=plan.duration_days - random.randint(1, 7))
            else:
                start = today - timedelta(days=random.randint(0, plan.duration_days - 10))
            sub = Subscription.objects.create(member=m, plan=plan, start_date=start)
            paid = sub.price if random.random() > 0.2 else sub.price / 2
            Payment.objects.create(member=m, subscription=sub, amount=paid, paid_on=start,
                                   method=random.choice(["cash", "cash", "card", "transfer"]), note=f"اشتراك {plan.name}")

            for d in random.sample(range(0, 30), random.randint(0, 12)):
                ci = timezone.now() - timedelta(days=d, hours=random.randint(0, 6))
                Attendance.objects.create(member=m, check_in=ci, branch=branch,
                                          check_out=None if d == 0 else ci + timedelta(minutes=random.randint(45, 120)))

        schedule = [("يوغا", 1, 0, time(9)), ("كروس فِت", 2, 1, time(18)), ("زومبا", 1, 2, time(17)),
                    ("بناء عضلات", 0, 3, time(19)), ("كروس فِت", 2, 5, time(18)), ("يوغا", 1, 6, time(10))]
        for name, t, day, start in schedule:
            c = GymClass.objects.create(name=name, trainer=trainers[t], day_of_week=day, start_time=start, branch=trainers[t].branch,
                                        end_time=time(start.hour + 1), capacity=15)
            here = [m for m in members if m.branch_id == c.branch_id]
            c.members.set(random.sample(here, min(len(here), random.randint(3, 12))))

        self.stdout.write(self.style.SUCCESS("تمت إضافة البيانات التجريبية بنجاح."))

    @transaction.atomic
    def app_content(self):
        """خصائص الباقات والأبواب والكورسات وعضو يجرّب التطبيق. يعمل أيضاً على قاعدة فيها بيانات، ولا يكرر شيئاً."""
        if not Feature.objects.exists():
            features = [Feature.objects.create(name=n, icon=i, description=d, order=k) for k, (n, i, d) in enumerate(FEATURES)]
            for name, price, count, text in [("بلس شهري", 250000, 3, "الصالة والحصص والساونا"), ("VIP شهري", 400000, 6, "كل شيء مفتوح")]:
                Plan.objects.get_or_create(name=name, defaults={"duration_days": 30, "price": price, "description": text})[0].features.set(features[:count])
            for plan in Plan.objects.filter(features=None):
                plan.features.set(features[:2 if plan.duration_days < 90 else 3 if plan.duration_days < 180 else 5])
        if not Door.objects.exists():
            for branch in dict.fromkeys(self.b):
                Door.objects.create(name=f"الباب الرئيسي - {branch.name}", branch=branch)
            for name in ["الساونا", "المسبح"]:
                feature = Feature.objects.filter(name=name).first()
                if feature:
                    Door.objects.create(name=f"باب {name}", feature=feature, branch=self.b[0])
        if not Course.objects.exists():
            for k, (title, level, feature, text, exercises) in enumerate(COURSES):
                course = Course.objects.create(title=title, level=level, description=text, order=k, trainer=Trainer.objects.first(),
                                               feature=Feature.objects.filter(name=feature).first() if feature else None)
                for j, (name, figure, muscles, equipment, sets, reps, rest, steps, mistakes, breathing) in enumerate(exercises):
                    Exercise.objects.create(course=course, order=j, name=name, figure=figure, muscles=muscles, equipment=equipment, sets=sets,
                                            reps=reps, rest_seconds=rest, steps=steps, mistakes=mistakes, breathing=breathing)

        phone = "0999000011"
        if not Member.objects.filter(phone=phone).exists():
            user = get_user_model().objects.create_user(phone, password="gym12345")
            today = timezone.localdate()
            rami = Member.objects.create(user=user, full_name="رامي التجريبي", phone=phone, weight=78, height=178, branch=self.b[0],
                                         joined_on=today - timedelta(days=70))
            plan = Plan.objects.filter(name="بلس شهري").first() or Plan.objects.first()
            for start, paid in [(today - timedelta(days=50), plan.price), (today - timedelta(days=20), plan.price - 50000)]:
                sub = Subscription.objects.create(member=rami, plan=plan, start_date=start)
                Payment.objects.create(member=rami, subscription=sub, amount=paid, paid_on=start, note=f"اشتراك {plan.name}")
            noon = timezone.localtime().replace(hour=17, minute=30, second=0, microsecond=0)
            for days, minutes in [(1, 95), (2, 70), (4, 110), (6, 80), (8, 60), (9, 120), (11, 75)]:
                at = noon - timedelta(days=days)
                Attendance.objects.create(member=rami, check_in=at, check_out=at + timedelta(minutes=minutes), branch=self.b[0])
            self.stdout.write(f"عضو للتجربة في التطبيق: {phone} / gym12345")

        # عضوة لها حساب ونسيت كلمة المرور: يظهر طلبها في لوحة التحكم
        if not PasswordRequest.objects.exists():
            lina = Member.objects.filter(user__isnull=True, branch=self.b[0], gender="F").first()
            if lina:
                lina.user = get_user_model().objects.create_user(lina.phone, password=secrets.token_urlsafe(12))
                lina.save(update_fields=["user"])
                PasswordRequest.objects.create(member=lina)
