from datetime import timedelta

from django.db import models
from django.utils import timezone


class Plan(models.Model):
    """باقة اشتراك (شهري، ربع سنوي، ...)."""

    name = models.CharField("اسم الباقة", max_length=100)
    duration_days = models.PositiveIntegerField("المدة (أيام)", default=30)
    price = models.DecimalField("السعر", max_digits=10, decimal_places=2)
    description = models.TextField("الوصف", blank=True)
    is_active = models.BooleanField("فعّالة", default=True)

    class Meta:
        verbose_name = "باقة"
        verbose_name_plural = "الباقات"
        ordering = ["duration_days"]

    def __str__(self):
        return f"{self.name} ({self.duration_days} يوم)"


class Trainer(models.Model):
    full_name = models.CharField("الاسم الكامل", max_length=150)
    phone = models.CharField("الهاتف", max_length=30, blank=True)
    specialty = models.CharField("الاختصاص", max_length=100, blank=True)
    salary = models.DecimalField("الراتب", max_digits=10, decimal_places=2, default=0)
    hired_on = models.DateField("تاريخ التعيين", default=timezone.localdate)
    is_active = models.BooleanField("على رأس العمل", default=True)

    class Meta:
        verbose_name = "مدرّب"
        verbose_name_plural = "المدرّبون"
        ordering = ["full_name"]

    def __str__(self):
        return self.full_name


class Member(models.Model):
    GENDER_CHOICES = [("M", "ذكر"), ("F", "أنثى")]

    full_name = models.CharField("الاسم الكامل", max_length=150)
    phone = models.CharField("الهاتف", max_length=30, unique=True)
    gender = models.CharField("الجنس", max_length=1, choices=GENDER_CHOICES, default="M")
    birth_date = models.DateField("تاريخ الميلاد", null=True, blank=True)
    address = models.CharField("العنوان", max_length=255, blank=True)
    weight = models.DecimalField("الوزن (كغ)", max_digits=5, decimal_places=1, null=True, blank=True)
    height = models.DecimalField("الطول (سم)", max_digits=5, decimal_places=1, null=True, blank=True)
    trainer = models.ForeignKey(
        Trainer, verbose_name="المدرّب", on_delete=models.SET_NULL, null=True, blank=True, related_name="members"
    )
    notes = models.TextField("ملاحظات", blank=True)
    joined_on = models.DateField("تاريخ الانتساب", default=timezone.localdate)

    class Meta:
        verbose_name = "عضو"
        verbose_name_plural = "الأعضاء"
        ordering = ["-joined_on", "full_name"]

    def __str__(self):
        return self.full_name

    @property
    def current_subscription(self):
        today = timezone.localdate()
        return (
            self.subscriptions.filter(start_date__lte=today, end_date__gte=today)
            .order_by("-end_date")
            .first()
        )

    @property
    def is_active(self):
        return self.current_subscription is not None

    @property
    def bmi(self):
        if self.weight and self.height:
            h = float(self.height) / 100
            return round(float(self.weight) / (h * h), 1)
        return None

    @property
    def total_paid(self):
        return sum(p.amount for p in self.payments.all())


class Subscription(models.Model):
    member = models.ForeignKey(Member, verbose_name="العضو", on_delete=models.CASCADE, related_name="subscriptions")
    plan = models.ForeignKey(Plan, verbose_name="الباقة", on_delete=models.PROTECT, related_name="subscriptions")
    start_date = models.DateField("تاريخ البدء", default=timezone.localdate)
    end_date = models.DateField("تاريخ الانتهاء", blank=True)
    price = models.DecimalField("السعر", max_digits=10, decimal_places=2, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "اشتراك"
        verbose_name_plural = "الاشتراكات"
        ordering = ["-start_date"]

    def __str__(self):
        return f"{self.member} - {self.plan.name}"

    def save(self, *args, **kwargs):
        if not self.end_date:
            self.end_date = self.start_date + timedelta(days=self.plan.duration_days - 1)
        if self.price is None:
            self.price = self.plan.price
        super().save(*args, **kwargs)

    @property
    def is_current(self):
        today = timezone.localdate()
        return self.start_date <= today <= self.end_date

    @property
    def days_left(self):
        return (self.end_date - timezone.localdate()).days

    @property
    def amount_paid(self):
        return sum(p.amount for p in self.payments.all())

    @property
    def balance(self):
        return self.price - self.amount_paid


class Payment(models.Model):
    METHOD_CHOICES = [("cash", "نقداً"), ("card", "بطاقة"), ("transfer", "تحويل")]

    member = models.ForeignKey(Member, verbose_name="العضو", on_delete=models.CASCADE, related_name="payments")
    subscription = models.ForeignKey(
        Subscription, verbose_name="الاشتراك", on_delete=models.SET_NULL, null=True, blank=True, related_name="payments"
    )
    amount = models.DecimalField("المبلغ", max_digits=10, decimal_places=2)
    method = models.CharField("طريقة الدفع", max_length=10, choices=METHOD_CHOICES, default="cash")
    paid_on = models.DateField("تاريخ الدفع", default=timezone.localdate)
    note = models.CharField("ملاحظة", max_length=255, blank=True)

    class Meta:
        verbose_name = "دفعة"
        verbose_name_plural = "المدفوعات"
        ordering = ["-paid_on", "-id"]

    def __str__(self):
        return f"{self.member} - {self.amount}"


class Attendance(models.Model):
    member = models.ForeignKey(Member, verbose_name="العضو", on_delete=models.CASCADE, related_name="attendances")
    check_in = models.DateTimeField("وقت الدخول", default=timezone.now)
    check_out = models.DateTimeField("وقت الخروج", null=True, blank=True)

    class Meta:
        verbose_name = "حضور"
        verbose_name_plural = "سجل الحضور"
        ordering = ["-check_in"]

    def __str__(self):
        return f"{self.member} - {self.check_in:%Y-%m-%d %H:%M}"


class GymClass(models.Model):
    DAY_CHOICES = [
        (0, "الاثنين"), (1, "الثلاثاء"), (2, "الأربعاء"), (3, "الخميس"),
        (4, "الجمعة"), (5, "السبت"), (6, "الأحد"),
    ]

    name = models.CharField("اسم الحصة", max_length=100)
    trainer = models.ForeignKey(
        Trainer, verbose_name="المدرّب", on_delete=models.SET_NULL, null=True, blank=True, related_name="classes"
    )
    day_of_week = models.IntegerField("اليوم", choices=DAY_CHOICES)
    start_time = models.TimeField("وقت البدء")
    end_time = models.TimeField("وقت الانتهاء")
    capacity = models.PositiveIntegerField("السعة", default=20)
    members = models.ManyToManyField(Member, verbose_name="المشتركون", blank=True, related_name="classes")

    class Meta:
        verbose_name = "حصة"
        verbose_name_plural = "جدول الحصص"
        ordering = ["day_of_week", "start_time"]

    def __str__(self):
        return f"{self.name} - {self.get_day_of_week_display()}"
