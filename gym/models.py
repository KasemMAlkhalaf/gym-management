import hashlib
import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Branch(models.Model):
    """فرع من فروع النادي. الباقات والخصائص والكورسات مشتركة بين الفروع، واشتراك العضو يفتح كل الفروع."""

    name = models.CharField("اسم الفرع", max_length=100, unique=True)
    address = models.CharField("العنوان", max_length=255, blank=True)
    phone = models.CharField("هاتف الفرع", max_length=30, blank=True)
    is_active = models.BooleanField("يعمل", default=True)

    class Meta:
        verbose_name = "فرع"
        verbose_name_plural = "الفروع"
        ordering = ["id"]

    def __str__(self):
        return self.name


class Staff(models.Model):
    """موظف يدخل لوحة الإدارة. المالك يرى كل الفروع، وغيره يرى فرعه فقط."""

    OWNER, MANAGER, FLOOR, RECEPTION = "owner", "manager", "floor", "reception"
    ROLES = [(OWNER, "مالك الشركة"), (MANAGER, "مدير فرع"), (FLOOR, "مدير صالة"), (RECEPTION, "موظف استقبال")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, verbose_name="حساب الدخول", on_delete=models.CASCADE, related_name="staff")
    full_name = models.CharField("الاسم الكامل", max_length=150)
    phone = models.CharField("الهاتف", max_length=30, blank=True)
    role = models.CharField("الصلاحية", max_length=10, choices=ROLES, default=RECEPTION)
    branch = models.ForeignKey(Branch, verbose_name="الفرع", on_delete=models.PROTECT, null=True, blank=True, related_name="staff",
                               help_text="المالك بلا فرع: يرى كل الفروع.")
    created_at = models.DateTimeField("تاريخ الإضافة", auto_now_add=True)

    class Meta:
        verbose_name = "موظف"
        verbose_name_plural = "الموظفون"
        ordering = ["branch_id", "role", "full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.get_role_display()})"


class Feature(models.Model):
    """خاصية يعطيها الاشتراك: الساونا، المسبح، الحصص..."""

    name = models.CharField("الخاصية", max_length=80, unique=True)
    icon = models.CharField("الأيقونة", max_length=40, default="check-circle",
                            help_text="اسم أيقونة من Bootstrap Icons، مثل droplet أو water")
    description = models.CharField("الوصف", max_length=200, blank=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "خاصية"
        verbose_name_plural = "خصائص الاشتراكات"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class Plan(models.Model):
    """باقة اشتراك (شهري، ربع سنوي، ...)."""

    name = models.CharField("اسم الباقة", max_length=100)
    duration_days = models.PositiveIntegerField("المدة (أيام)", default=30)
    price = models.DecimalField("السعر", max_digits=10, decimal_places=2)
    description = models.TextField("الوصف", blank=True)
    is_active = models.BooleanField("فعّالة", default=True)
    features = models.ManyToManyField(Feature, verbose_name="الخصائص", blank=True, related_name="plans")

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
    branch = models.ForeignKey(Branch, verbose_name="الفرع", on_delete=models.PROTECT, null=True, blank=True, related_name="trainers")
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
    SOURCES = [("staff", "سجّله الاستقبال"), ("app", "أنشأ حسابه من التطبيق")]

    # حساب العضو لدخول صفحته (اسم المستخدم = رقم الهاتف)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, verbose_name="حساب الدخول", on_delete=models.SET_NULL,
                                null=True, blank=True, editable=False, related_name="member")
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
    branch = models.ForeignKey(Branch, verbose_name="الفرع", on_delete=models.PROTECT, null=True, blank=True, related_name="members")
    source = models.CharField("طريقة التسجيل", max_length=5, choices=SOURCES, default="staff", editable=False)

    class Meta:
        verbose_name = "عضو"
        verbose_name_plural = "الأعضاء"
        ordering = ["-joined_on", "full_name"]

    def __str__(self):
        return self.full_name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.user_id and self.user.username != self.phone:
            self.user.username = self.phone
            self.user.save(update_fields=["username"])

    def has_feature(self, feature):
        sub = self.current_subscription
        return sub is not None and (feature is None or sub.plan.features.filter(pk=feature.pk).exists())

    @property
    def next_start_date(self):
        """التجديد يبدأ بعد انتهاء آخر اشتراك إن كان ما يزال سارياً."""
        today = timezone.localdate()
        last = self.subscriptions.order_by("-end_date").first()
        return last.end_date + timedelta(days=1) if last and last.end_date >= today else today

    @property
    def open_attendance(self):
        """الزيارة المفتوحة الآن (لم يُسجَّل خروجها)."""
        since = timezone.now() - timedelta(hours=Attendance.MAX_HOURS)
        return self.attendances.filter(check_out__isnull=True, check_in__gte=since).first()

    @property
    def active_mandate(self):
        return self.mandates.filter(status="active").first()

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
    METHOD_CHOICES = [("cash", "نقداً"), ("card", "بطاقة"), ("transfer", "تحويل"), ("teryaq", "ترياق بنك")]
    # ترياق بنك تسجَّل من البنك فقط، لا يدوياً
    MANUAL_METHODS = METHOD_CHOICES[:3]

    member = models.ForeignKey(Member, verbose_name="العضو", on_delete=models.CASCADE, related_name="payments")
    subscription = models.ForeignKey(
        Subscription, verbose_name="الاشتراك", on_delete=models.SET_NULL, null=True, blank=True, related_name="payments"
    )
    amount = models.DecimalField("المبلغ", max_digits=10, decimal_places=2)
    method = models.CharField("طريقة الدفع", max_length=10, choices=METHOD_CHOICES, default="cash")
    paid_on = models.DateField("تاريخ الدفع", default=timezone.localdate)
    note = models.CharField("ملاحظة", max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="سجّلها", on_delete=models.SET_NULL, null=True, blank=True,
                                   editable=False, related_name="+")

    class Meta:
        verbose_name = "دفعة"
        verbose_name_plural = "المدفوعات"
        ordering = ["-paid_on", "-id"]

    def __str__(self):
        return f"{self.member} - {self.amount}"


class Attendance(models.Model):
    # زيارة أقدم من هذا دون خروج = نسي العضو تسجيل خروجه
    MAX_HOURS = 12

    member = models.ForeignKey(Member, verbose_name="العضو", on_delete=models.CASCADE, related_name="attendances")
    check_in = models.DateTimeField("وقت الدخول", default=timezone.now)
    check_out = models.DateTimeField("وقت الخروج", null=True, blank=True)
    branch = models.ForeignKey(Branch, verbose_name="الفرع", on_delete=models.PROTECT, null=True, blank=True, related_name="attendances")

    class Meta:
        verbose_name = "حضور"
        verbose_name_plural = "سجل الحضور"
        ordering = ["-check_in"]

    def __str__(self):
        return f"{self.member} - {self.check_in:%Y-%m-%d %H:%M}"

    @property
    def is_open(self):
        return self.check_out is None and self.check_in >= timezone.now() - timedelta(hours=self.MAX_HOURS)

    @property
    def minutes(self):
        """مدة الزيارة بالدقائق؛ حتى الآن إن كان ما يزال في الداخل، و0 إن نسي تسجيل الخروج."""
        end = self.check_out or (timezone.now() if self.is_open else None)
        return max(0, int((end - self.check_in).total_seconds() // 60)) if end else 0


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
    branch = models.ForeignKey(Branch, verbose_name="الفرع", on_delete=models.PROTECT, null=True, blank=True, related_name="classes")
    members = models.ManyToManyField(Member, verbose_name="المشتركون", blank=True, related_name="classes")

    class Meta:
        verbose_name = "حصة"
        verbose_name_plural = "جدول الحصص"
        ordering = ["day_of_week", "start_time"]

    def __str__(self):
        return f"{self.name} - {self.get_day_of_week_display()}"


class MemberToken(models.Model):
    """جلسة العضو في التطبيق. نخزّن بصمة الرمز فقط."""

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="tokens")
    digest = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def issue(cls, member):
        raw = secrets.token_urlsafe(32)
        cls.objects.create(member=member, digest=hashlib.sha256(raw.encode()).hexdigest())
        return raw

    @classmethod
    def find(cls, raw):
        return cls.objects.select_related("member__user").filter(
            digest=hashlib.sha256(raw.encode()).hexdigest(), member__user__is_active=True).first()


class PasswordRequest(models.Model):
    """العضو نسي كلمة المرور فطلب من التطبيق؛ يظهر الطلب لموظفي فرعه ليعطوه كلمة جديدة."""

    member = models.ForeignKey(Member, verbose_name="العضو", on_delete=models.CASCADE, related_name="password_requests")
    created_at = models.DateTimeField("وقت الطلب", auto_now_add=True)
    handled_at = models.DateTimeField("وقت المعالجة", null=True, blank=True)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="عالجه", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")

    class Meta:
        verbose_name = "طلب كلمة مرور"
        verbose_name_plural = "طلبات نسيان كلمة المرور"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["member"], condition=Q(handled_at__isnull=True), name="one_open_password_request"),
        ]


# ---------------------------------------------------------------- الأبواب
def new_door_key():
    return secrets.token_urlsafe(32)


class Door(models.Model):
    """باب يُفتح برمز QR. الباب الرئيسي بلا خاصية؛ باب الساونا مثلاً يحتاج خاصية الساونا."""

    name = models.CharField("اسم الباب", max_length=80)
    feature = models.ForeignKey(Feature, verbose_name="الخاصية المطلوبة", on_delete=models.PROTECT, null=True, blank=True,
                                related_name="doors", help_text="اتركه فارغاً للباب الرئيسي (يسجّل الدخول والخروج).")
    key = models.CharField("مفتاح الجهاز", max_length=64, unique=True, default=new_door_key, editable=False)
    branch = models.ForeignKey(Branch, verbose_name="الفرع", on_delete=models.PROTECT, null=True, blank=True, related_name="doors")
    is_active = models.BooleanField("يعمل", default=True)

    class Meta:
        verbose_name = "باب"
        verbose_name_plural = "الأبواب"
        ordering = ["id"]

    def __str__(self):
        return self.name


class AccessLog(models.Model):
    """كل مسح عند باب، مقبولاً كان أو مرفوضاً."""

    ACTIONS = [("in", "دخول"), ("out", "خروج"), ("pass", "مرور"), ("deny", "رفض")]

    door = models.ForeignKey(Door, verbose_name="الباب", on_delete=models.CASCADE, related_name="logs")
    member = models.ForeignKey(Member, verbose_name="العضو", on_delete=models.CASCADE, null=True, blank=True, related_name="access_logs")
    action = models.CharField("العملية", max_length=5, choices=ACTIONS)
    message = models.CharField("الرسالة", max_length=200)
    token_hash = models.CharField(max_length=64, unique=True, null=True, editable=False)  # الرمز يفتح مرة واحدة
    at = models.DateTimeField("الوقت", default=timezone.now, db_index=True)

    class Meta:
        verbose_name = "حركة باب"
        verbose_name_plural = "سجل الأبواب"
        ordering = ["-id"]

    @property
    def granted(self):
        return self.action != "deny"


# ---------------------------------------------------------------- الكورسات
class Course(models.Model):
    LEVELS = [("beginner", "مبتدئ"), ("middle", "متوسط"), ("advanced", "متقدم")]

    title = models.CharField("اسم الكورس", max_length=120)
    description = models.TextField("الوصف", blank=True)
    level = models.CharField("المستوى", max_length=10, choices=LEVELS, default="beginner")
    trainer = models.ForeignKey(Trainer, verbose_name="المدرّب", on_delete=models.SET_NULL, null=True, blank=True, related_name="courses")
    feature = models.ForeignKey(Feature, verbose_name="الخاصية المطلوبة", on_delete=models.PROTECT, null=True, blank=True,
                                related_name="courses", help_text="اتركه فارغاً ليفتح لكل من عنده اشتراك ساري.")
    is_active = models.BooleanField("ظاهر للأعضاء", default=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "كورس"
        verbose_name_plural = "الكورسات"
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


class Exercise(models.Model):
    from .figures import CHOICES as FIGURES

    course = models.ForeignKey(Course, verbose_name="الكورس", on_delete=models.CASCADE, related_name="exercises")
    name = models.CharField("التمرين", max_length=120)
    muscles = models.CharField("العضلات", max_length=150, blank=True)
    equipment = models.CharField("المعدات", max_length=150, blank=True)
    sets = models.PositiveSmallIntegerField("الجولات", default=3)
    reps = models.CharField("التكرارات", max_length=40, default="10-12", help_text="مثل 10-12 أو 30 ثانية")
    rest_seconds = models.PositiveSmallIntegerField("الراحة (ثانية)", default=60)
    steps = models.TextField("طريقة الأداء", help_text="كل خطوة في سطر")
    mistakes = models.TextField("أخطاء شائعة", blank=True, help_text="كل خطأ في سطر")
    breathing = models.CharField("التنفّس", max_length=200, blank=True)
    figure = models.CharField("الرسم المتحرك", max_length=20, choices=FIGURES, blank=True)
    video_url = models.URLField("رابط فيديو", blank=True)
    order = models.PositiveSmallIntegerField("الترتيب", default=0)

    class Meta:
        verbose_name = "تمرين"
        verbose_name_plural = "التمارين"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name

    @property
    def step_list(self):
        return [s.strip() for s in self.steps.splitlines() if s.strip()]

    @property
    def mistake_list(self):
        return [s.strip() for s in self.mistakes.splitlines() if s.strip()]

    @property
    def svg(self):
        from .figures import svg
        return svg(self.figure)

    @property
    def figure_frames(self):
        from .figures import frames
        return frames(self.figure)


# ---------------------------------------------------------------- ترياق بنك
class BankMandate(models.Model):
    """تفويض خصم تلقائي وافق عليه العضو من تطبيق ترياق بنك (حد أقصى للمبلغ)."""

    STATUS = [("pending", "بانتظار موافقتك في ترياق بنك"), ("active", "مفعّل"), ("ended", "متوقف")]

    member = models.ForeignKey(Member, verbose_name="العضو", on_delete=models.CASCADE, related_name="mandates")
    plan = models.ForeignKey(Plan, verbose_name="الباقة", on_delete=models.PROTECT, related_name="mandates")
    mandate_id = models.CharField("رقم التفويض", max_length=40, unique=True)
    qr_payload = models.CharField(max_length=120)
    max_amount = models.DecimalField("الحد الأقصى", max_digits=10, decimal_places=2)
    status = models.CharField("الحالة", max_length=10, choices=STATUS, default="pending")
    approved_on = models.DateField("تاريخ الموافقة", null=True, blank=True)
    last_try = models.DateField("آخر محاولة", null=True, blank=True)
    last_error = models.CharField("آخر خطأ", max_length=255, blank=True)
    bank_cancelled = models.BooleanField("أُلغي لدى البنك", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "خصم تلقائي"
        verbose_name_plural = "الخصم التلقائي"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["member"], condition=Q(status="active"), name="one_active_mandate_per_member"),
        ]

    def __str__(self):
        return f"{self.member} - {self.plan.name}"


class BankCharge(models.Model):
    """عملية دفع عبر ترياق بنك: يدفعها العضو من تطبيقه، أو خصم تلقائي."""

    STATUS = [("pending", "بانتظار الدفع"), ("succeeded", "مدفوعة"), ("failed", "فشلت"), ("closed", "أُلغيت أو انتهت")]

    member = models.ForeignKey(Member, verbose_name="العضو", on_delete=models.CASCADE, related_name="bank_charges")
    plan = models.ForeignKey(Plan, verbose_name="الباقة", on_delete=models.PROTECT, related_name="bank_charges")
    subscription = models.ForeignKey(Subscription, verbose_name="الاشتراك", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="bank_charges")
    for_balance = models.BooleanField("سداد متبقٍ", default=False)  # وإلا فهو اشتراك جديد بالباقة
    mandate = models.ForeignKey(BankMandate, verbose_name="الخصم التلقائي", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="charges")
    payment = models.OneToOneField(Payment, verbose_name="الدفعة", on_delete=models.SET_NULL, null=True, blank=True, related_name="bank_charge")
    amount = models.DecimalField("المبلغ", max_digits=10, decimal_places=2)
    status = models.CharField("الحالة", max_length=10, choices=STATUS, default="pending")
    key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)  # مفتاح عدم التكرار لدى البنك
    intent_id = models.CharField("رقم العملية", max_length=40, unique=True, null=True, blank=True)
    qr_payload = models.CharField(max_length=120, blank=True)
    error = models.CharField("الخطأ", max_length=255, blank=True)
    created_at = models.DateTimeField("التاريخ", auto_now_add=True)

    class Meta:
        verbose_name = "عملية ترياق بنك"
        verbose_name_plural = "عمليات ترياق بنك"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["mandate"], condition=Q(status="pending"), name="one_pending_charge_per_mandate"),
        ]

    def __str__(self):
        return f"{self.member} - {self.amount}"
