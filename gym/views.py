import secrets
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, ProtectedError, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView

from . import access
from .forms import (
    CheckInForm, CourseForm, DoorForm, ExerciseForm, FeatureForm, GymClassForm, MemberForm, PaymentForm, PlanForm,
    SubscriptionForm, TrainerForm,
)
from .mixins import StaffRequiredMixin
from .models import (
    AccessLog, Attendance, Course, Door, Exercise, Feature, GymClass, Member, Payment, Plan, Subscription, Trainer,
)


def active_member_ids(today=None):
    today = today or timezone.localdate()
    return Subscription.objects.filter(start_date__lte=today, end_date__gte=today).values("member_id")


# ---------------------------------------------------------------- Generic helpers
class TitledMixin(StaffRequiredMixin):
    title = ""
    success_message = ""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = self.title
        ctx["cancel_url"] = self.request.GET.get("next") or self.success_url
        return ctx

    def form_valid(self, form):
        resp = super().form_valid(form)
        if self.success_message:
            messages.success(self.request, self.success_message)
        return resp


class BaseCreate(TitledMixin, CreateView):
    template_name = "gym/form.html"


class BaseUpdate(TitledMixin, UpdateView):
    template_name = "gym/form.html"


class BaseDelete(TitledMixin, DeleteView):
    template_name = "gym/confirm_delete.html"
    success_message = "تم الحذف بنجاح."

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, "لا يمكن الحذف لأنه مستخدم في بيانات أخرى.")
            return redirect(self.get_success_url())


# ---------------------------------------------------------------- Dashboard
class DashboardView(StaffRequiredMixin, TemplateView):
    template_name = "gym/dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        today = timezone.localdate()
        month_start = today.replace(day=1)

        expiring = (
            Subscription.objects.select_related("member", "plan")
            .filter(end_date__gte=today, end_date__lte=today + timedelta(days=7))
            .exclude(member__subscriptions__start_date__gt=today)  # لم يجدد بعد
            .order_by("end_date")
        )

        six_months_ago = (month_start - timedelta(days=150)).replace(day=1)
        monthly = (
            Payment.objects.filter(paid_on__gte=six_months_ago)
            .annotate(m=TruncMonth("paid_on")).values("m")
            .annotate(total=Sum("amount")).order_by("m")
        )
        monthly = list(monthly)
        peak = max((r["total"] for r in monthly), default=0) or 1
        for r in monthly:
            r["pct"] = int(r["total"] * 100 / peak)

        ctx.update(
            total_members=Member.objects.count(),
            active_members=Member.objects.filter(id__in=active_member_ids(today)).count(),
            today_checkins=Attendance.objects.filter(check_in__date=today).count(),
            inside_now=Attendance.objects.filter(check_in__date=today, check_out__isnull=True).count(),
            month_revenue=Payment.objects.filter(paid_on__gte=month_start).aggregate(s=Sum("amount"))["s"] or 0,
            expiring=expiring[:10],
            recent_payments=Payment.objects.select_related("member")[:6],
            today_classes=GymClass.objects.filter(day_of_week=today.weekday()).select_related("trainer"),
            monthly=monthly,
            trainers_count=Trainer.objects.filter(is_active=True).count(),
        )
        return ctx


# ---------------------------------------------------------------- Members
class MemberListView(StaffRequiredMixin, ListView):
    model = Member
    template_name = "gym/member_list.html"
    paginate_by = 20

    def get_queryset(self):
        qs = Member.objects.select_related("trainer").prefetch_related("subscriptions__plan")
        q = self.request.GET.get("q", "").strip()
        if q:
            cond = Q(full_name__icontains=q) | Q(phone__icontains=q)
            if q.isdigit():
                cond |= Q(pk=int(q))
            qs = qs.filter(cond)
        status = self.request.GET.get("status")
        if status == "active":
            qs = qs.filter(id__in=active_member_ids())
        elif status == "expired":
            qs = qs.exclude(id__in=active_member_ids())
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["q"] = self.request.GET.get("q", "")
        ctx["status"] = self.request.GET.get("status", "")
        return ctx


class MemberDetailView(StaffRequiredMixin, DetailView):
    model = Member
    template_name = "gym/member_detail.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        m = self.object
        ctx["subscriptions"] = m.subscriptions.select_related("plan").prefetch_related("payments")
        ctx["payments"] = m.payments.select_related("subscription__plan")[:20]
        ctx["attendances"] = m.attendances.all()[:15]
        ctx["visits_month"] = m.attendances.filter(check_in__date__gte=timezone.localdate().replace(day=1)).count()
        ctx["balance"] = sum((s.balance for s in ctx["subscriptions"]), Decimal(0))
        ctx["mandate"] = m.active_mandate
        return ctx


class MemberCreateView(BaseCreate):
    model = Member
    form_class = MemberForm
    title = "إضافة عضو جديد"
    success_message = "تمت إضافة العضو."

    def get_success_url(self):
        return reverse("subscription_add") + f"?member={self.object.pk}"


class MemberUpdateView(BaseUpdate):
    model = Member
    form_class = MemberForm
    title = "تعديل بيانات العضو"
    success_message = "تم حفظ التعديلات."

    def get_success_url(self):
        return reverse("member_detail", args=[self.object.pk])


class MemberAccountView(StaffRequiredMixin, View):
    """ينشئ حساب دخول للعضو أو يعطيه كلمة مرور جديدة. تظهر الكلمة مرة واحدة."""

    ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"

    @transaction.atomic
    def post(self, request, pk):
        member = get_object_or_404(Member, pk=pk)
        password = "".join(secrets.choice(self.ALPHABET) for _ in range(8))
        User = get_user_model()
        if member.user is None:
            if User.objects.filter(username=member.phone).exists():
                messages.error(request, "رقم الهاتف مستخدم كاسم حساب آخر.")
                return redirect("member_detail", pk=pk)
            member.user = User.objects.create_user(member.phone, password=password)
            member.save(update_fields=["user"])
        else:
            member.user.set_password(password)
            member.user.save(update_fields=["password"])
            member.tokens.all().delete()
        messages.success(request, f"حساب التطبيق: الهاتف {member.phone} وكلمة المرور {password} — أعطِها للعضو الآن، لن تظهر مجدداً.")
        return redirect("member_detail", pk=pk)


class MemberDeleteView(BaseDelete):
    model = Member
    title = "حذف عضو"
    success_url = reverse_lazy("member_list")


# ---------------------------------------------------------------- Plans
class PlanListView(StaffRequiredMixin, ListView):
    template_name = "gym/plan_list.html"
    queryset = Plan.objects.annotate(subs=Count("subscriptions")).prefetch_related("features")


class PlanCreateView(BaseCreate):
    model = Plan
    form_class = PlanForm
    title = "إضافة باقة"
    success_message = "تمت إضافة الباقة."
    success_url = reverse_lazy("plan_list")


class PlanUpdateView(BaseUpdate):
    model = Plan
    form_class = PlanForm
    title = "تعديل باقة"
    success_message = "تم حفظ الباقة."
    success_url = reverse_lazy("plan_list")


class PlanDeleteView(BaseDelete):
    model = Plan
    title = "حذف باقة"
    success_url = reverse_lazy("plan_list")

    def form_valid(self, form):
        if self.object.subscriptions.exists():
            messages.error(self.request, "لا يمكن حذف باقة مرتبطة باشتراكات؛ يمكنك تعطيلها بدلاً من ذلك.")
            return redirect("plan_list")
        return super().form_valid(form)


# ---------------------------------------------------------------- Trainers
class TrainerListView(StaffRequiredMixin, ListView):
    template_name = "gym/trainer_list.html"
    queryset = Trainer.objects.annotate(members_count=Count("members", distinct=True), classes_count=Count("classes", distinct=True))


class TrainerCreateView(BaseCreate):
    model = Trainer
    form_class = TrainerForm
    title = "إضافة مدرّب"
    success_message = "تمت إضافة المدرّب."
    success_url = reverse_lazy("trainer_list")


class TrainerUpdateView(BaseUpdate):
    model = Trainer
    form_class = TrainerForm
    title = "تعديل مدرّب"
    success_message = "تم حفظ بيانات المدرّب."
    success_url = reverse_lazy("trainer_list")


class TrainerDeleteView(BaseDelete):
    model = Trainer
    title = "حذف مدرّب"
    success_url = reverse_lazy("trainer_list")


# ---------------------------------------------------------------- Subscriptions
class SubscriptionListView(StaffRequiredMixin, ListView):
    template_name = "gym/subscription_list.html"
    paginate_by = 25

    def get_queryset(self):
        qs = Subscription.objects.select_related("member", "plan").prefetch_related("payments")
        today = timezone.localdate()
        f = self.request.GET.get("f")
        if f == "current":
            qs = qs.filter(start_date__lte=today, end_date__gte=today)
        elif f == "expired":
            qs = qs.filter(end_date__lt=today)
        elif f == "soon":
            qs = qs.filter(end_date__gte=today, end_date__lte=today + timedelta(days=7))
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["f"] = self.request.GET.get("f", "")
        return ctx


class SubscriptionCreateView(BaseCreate):
    model = Subscription
    form_class = SubscriptionForm
    title = "اشتراك جديد / تجديد"
    success_url = reverse_lazy("subscription_list")

    def get_initial(self):
        initial = super().get_initial()
        member_id = self.request.GET.get("member")
        if member_id:
            member = get_object_or_404(Member, pk=member_id)
            initial["member"] = member
            initial["start_date"] = member.next_start_date
        return initial

    @transaction.atomic
    def form_valid(self, form):
        sub = form.save()
        paid = form.cleaned_data.get("paid_now")
        if paid is None:
            paid = sub.price
        if paid > 0:
            Payment.objects.create(
                member=sub.member, subscription=sub, amount=paid,
                method=form.cleaned_data["method"], note=f"اشتراك {sub.plan.name}",
            )
        messages.success(self.request, f"تم تسجيل الاشتراك حتى {sub.end_date:%Y-%m-%d}.")
        return redirect("member_detail", pk=sub.member_id)


class SubscriptionDeleteView(BaseDelete):
    model = Subscription
    title = "حذف اشتراك"
    success_url = reverse_lazy("subscription_list")


# ---------------------------------------------------------------- Payments
class PaymentListView(StaffRequiredMixin, ListView):
    template_name = "gym/payment_list.html"
    paginate_by = 30

    def get_queryset(self):
        qs = Payment.objects.select_related("member", "subscription__plan")
        d1, d2 = self.request.GET.get("from"), self.request.GET.get("to")
        if d1:
            qs = qs.filter(paid_on__gte=d1)
        if d2:
            qs = qs.filter(paid_on__lte=d2)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        qs = self.object_list
        ctx["total"] = qs.aggregate(s=Sum("amount"))["s"] or 0
        ctx["by_method"] = qs.values("method").annotate(s=Sum("amount")).order_by("-s")
        ctx["methods"] = dict(Payment.METHOD_CHOICES)
        ctx["d1"] = self.request.GET.get("from", "")
        ctx["d2"] = self.request.GET.get("to", "")
        return ctx


class PaymentCreateView(BaseCreate):
    model = Payment
    form_class = PaymentForm
    title = "تسجيل دفعة"
    success_message = "تم تسجيل الدفعة."

    def get_initial(self):
        initial = super().get_initial()
        if self.request.GET.get("member"):
            initial["member"] = get_object_or_404(Member, pk=self.request.GET["member"])
        if self.request.GET.get("subscription"):
            sub = get_object_or_404(Subscription, pk=self.request.GET["subscription"])
            initial["subscription"] = sub
            initial["member"] = sub.member
            initial["amount"] = max(sub.balance, 0)
        return initial

    def get_success_url(self):
        return reverse("member_detail", args=[self.object.member_id])


class PaymentDeleteView(BaseDelete):
    model = Payment
    title = "حذف دفعة"
    success_url = reverse_lazy("payment_list")


# ---------------------------------------------------------------- Attendance
class CheckInView(StaffRequiredMixin, View):
    template_name = "gym/checkin.html"

    def context(self, form):
        today = timezone.localdate()
        return {
            "form": form,
            "today": Attendance.objects.filter(check_in__date=today).select_related("member"),
        }

    def get(self, request):
        return render(request, self.template_name, self.context(CheckInForm()))

    def post(self, request):
        form = CheckInForm(request.POST)
        if form.is_valid():
            q = form.cleaned_data["query"].strip()
            cond = Q(phone=q)
            if q.isdigit():
                cond |= Q(pk=int(q))
            member = Member.objects.filter(cond).first()
            if not member:
                messages.error(request, "لا يوجد عضو بهذا الرقم.")
            elif member.open_attendance:
                messages.warning(request, f"{member} مسجّل دخوله مسبقاً.")
            else:
                sub = member.current_subscription
                Attendance.objects.create(member=member)
                if sub:
                    messages.success(request, f"أهلاً {member}! متبقٍ على اشتراكه {sub.days_left} يوم.")
                else:
                    messages.warning(request, f"تم تسجيل دخول {member} — تنبيه: لا يوجد اشتراك ساري!")
            return redirect("checkin")
        return render(request, self.template_name, self.context(form))


class CheckOutView(StaffRequiredMixin, View):
    def post(self, request, pk):
        att = get_object_or_404(Attendance, pk=pk, check_out__isnull=True)
        att.check_out = timezone.now()
        att.save(update_fields=["check_out"])
        messages.info(request, f"تم تسجيل خروج {att.member}.")
        return redirect(request.POST.get("next") or "checkin")


class AttendanceListView(StaffRequiredMixin, ListView):
    template_name = "gym/attendance_list.html"
    paginate_by = 50

    def get_queryset(self):
        qs = Attendance.objects.select_related("member")
        d = self.request.GET.get("date")
        if d:
            qs = qs.filter(check_in__date=d)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["date"] = self.request.GET.get("date", "")
        return ctx


# ---------------------------------------------------------------- Classes
class ClassScheduleView(StaffRequiredMixin, TemplateView):
    template_name = "gym/class_list.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        classes = GymClass.objects.select_related("trainer").annotate(n=Count("members"))
        ctx["days"] = [
            (label, [c for c in classes if c.day_of_week == num]) for num, label in GymClass.DAY_CHOICES
        ]
        ctx["today_num"] = timezone.localdate().weekday()
        return ctx


class ClassCreateView(BaseCreate):
    model = GymClass
    form_class = GymClassForm
    title = "إضافة حصة"
    success_message = "تمت إضافة الحصة."
    success_url = reverse_lazy("class_list")


class ClassUpdateView(BaseUpdate):
    model = GymClass
    form_class = GymClassForm
    title = "تعديل حصة"
    success_message = "تم حفظ الحصة."
    success_url = reverse_lazy("class_list")


class ClassDeleteView(BaseDelete):
    model = GymClass
    title = "حذف حصة"
    success_url = reverse_lazy("class_list")


# ---------------------------------------------------------------- الخصائص
class FeatureListView(StaffRequiredMixin, ListView):
    template_name = "gym/feature_list.html"
    queryset = Feature.objects.prefetch_related("plans", "doors")


class FeatureCreateView(BaseCreate):
    model = Feature
    form_class = FeatureForm
    title = "إضافة خاصية"
    success_message = "تمت إضافة الخاصية."
    success_url = reverse_lazy("feature_list")


class FeatureUpdateView(BaseUpdate):
    model = Feature
    form_class = FeatureForm
    title = "تعديل خاصية"
    success_message = "تم حفظ الخاصية."
    success_url = reverse_lazy("feature_list")


class FeatureDeleteView(BaseDelete):
    model = Feature
    title = "حذف خاصية"
    success_url = reverse_lazy("feature_list")


# ---------------------------------------------------------------- الأبواب
class GateView(StaffRequiredMixin, TemplateView):
    """شاشة الباب: تبقى مفتوحة على جهاز عند المدخل وتمسح رموز الأعضاء."""

    template_name = "gym/gate.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["doors"] = Door.objects.filter(is_active=True)
        return ctx

    def post(self, request):
        door = get_object_or_404(Door, pk=request.POST.get("door"), is_active=True)
        return JsonResponse(access.scan(door, request.POST.get("token", "")))


class DoorListView(StaffRequiredMixin, ListView):
    template_name = "gym/door_list.html"
    queryset = Door.objects.select_related("feature")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["logs"] = AccessLog.objects.select_related("door", "member")[:30]
        ctx["scan_url"] = self.request.build_absolute_uri(reverse("door_scan"))
        return ctx


class DoorCreateView(BaseCreate):
    model = Door
    form_class = DoorForm
    title = "إضافة باب"
    success_message = "تمت إضافة الباب."
    success_url = reverse_lazy("door_list")


class DoorUpdateView(BaseUpdate):
    model = Door
    form_class = DoorForm
    title = "تعديل باب"
    success_message = "تم حفظ الباب."
    success_url = reverse_lazy("door_list")


class DoorDeleteView(BaseDelete):
    model = Door
    title = "حذف باب"
    success_url = reverse_lazy("door_list")


# ---------------------------------------------------------------- الكورسات
class CourseListView(StaffRequiredMixin, ListView):
    template_name = "gym/course_list.html"
    queryset = Course.objects.select_related("trainer", "feature").annotate(n=Count("exercises"))


class CourseDetailView(StaffRequiredMixin, DetailView):
    model = Course
    template_name = "gym/course_detail.html"


class CourseCreateView(BaseCreate):
    model = Course
    form_class = CourseForm
    title = "إضافة كورس"
    success_message = "تمت إضافة الكورس. أضف تمارينه الآن."

    def get_success_url(self):
        return reverse("course_detail", args=[self.object.pk])


class CourseUpdateView(BaseUpdate):
    model = Course
    form_class = CourseForm
    title = "تعديل كورس"
    success_message = "تم حفظ الكورس."

    def get_success_url(self):
        return reverse("course_detail", args=[self.object.pk])


class CourseDeleteView(BaseDelete):
    model = Course
    title = "حذف كورس"
    success_url = reverse_lazy("course_list")


class ExerciseCreateView(BaseCreate):
    model = Exercise
    form_class = ExerciseForm
    title = "إضافة تمرين"
    success_message = "تمت إضافة التمرين."

    def form_valid(self, form):
        form.instance.course = get_object_or_404(Course, pk=self.kwargs["course"])
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("course_detail", args=[self.object.course_id])


class ExerciseUpdateView(BaseUpdate):
    model = Exercise
    form_class = ExerciseForm
    title = "تعديل تمرين"
    success_message = "تم حفظ التمرين."

    def get_success_url(self):
        return reverse("course_detail", args=[self.object.course_id])


class ExerciseDeleteView(BaseDelete):
    model = Exercise
    title = "حذف تمرين"

    def get_success_url(self):
        return reverse("course_detail", args=[self.object.course_id])
