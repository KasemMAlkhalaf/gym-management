import random
import sys
from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from gym.models import Attendance, GymClass, Member, Payment, Plan, Subscription, Trainer

FIRST = ["أحمد", "محمد", "خالد", "عمر", "يوسف", "سامر", "رامي", "لؤي", "سارة", "ليلى", "نور", "هبة", "ريم", "مازن", "طارق", "باسل"]
LAST = ["الحلبي", "الشامي", "العلي", "الأحمد", "الخطيب", "النجار", "الحسن", "السيد", "الزعبي", "المصري"]


class Command(BaseCommand):
    help = "تعبئة قاعدة البيانات ببيانات تجريبية + إنشاء مستخدم admin/admin123"

    def handle(self, *args, **opts):
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # طرفية ويندوز
        User = get_user_model()
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "", "admin123")
            self.stdout.write("تم إنشاء المستخدم admin / admin123")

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
            Trainer.objects.create(full_name="كابتن وسيم", phone="0933000001", specialty="كمال أجسام", salary=2500000),
            Trainer.objects.create(full_name="كابتن رنا", phone="0933000002", specialty="لياقة ويوغا", salary=2200000),
            Trainer.objects.create(full_name="كابتن فادي", phone="0933000003", specialty="كروس فِت", salary=2300000),
        ]

        members = []
        for i in range(30):
            first = FIRST[i % len(FIRST)]
            m = Member.objects.create(
                full_name=f"{first} {random.choice(LAST)}",
                phone=f"09{random.randint(30, 99)}{random.randint(100000, 999999)}",
                gender="F" if first in ("سارة", "ليلى", "نور", "هبة", "ريم") else "M",
                weight=random.randint(55, 105), height=random.randint(155, 195),
                trainer=random.choice(trainers + [None]),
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
                Attendance.objects.create(member=m, check_in=ci,
                                          check_out=None if d == 0 else ci + timedelta(minutes=random.randint(45, 120)))

        schedule = [("يوغا", 1, 0, time(9)), ("كروس فِت", 2, 1, time(18)), ("زومبا", 1, 2, time(17)),
                    ("بناء عضلات", 0, 3, time(19)), ("كروس فِت", 2, 5, time(18)), ("يوغا", 1, 6, time(10))]
        for name, t, day, start in schedule:
            c = GymClass.objects.create(name=name, trainer=trainers[t], day_of_week=day, start_time=start,
                                        end_time=time(start.hour + 1), capacity=15)
            c.members.set(random.sample(members, random.randint(3, 12)))

        self.stdout.write(self.style.SUCCESS("تمت إضافة البيانات التجريبية بنجاح."))
