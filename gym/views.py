import secrets
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, ProtectedError, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView

from . import access
from .forms import (
    BranchForm, BranchMixin, CheckInForm, CourseForm, DoorForm, ExerciseForm, FeatureForm, GymClassForm, MemberForm, PaymentForm,
    PlanForm, StaffForm, SubscriptionForm, TrainerForm,
)
from .mixins import StaffRequiredMixin
from .models import (
    AccessLog, Attendance, Branch, Course, Door, Exercise, Feature, GymClass, Member, PasswordRequest, Payment, Plan, Staff,
    Subscription, Trainer,
)
from .roles import ALL, CAN_ADD, PERMS, SESSION_KEY

PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def new_password():
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(8))


def active_member_ids(today=None):
    today = today or timezone.localdate()
    return Subscription.objects.filter(start_date__lte=today, end_date__gte=today).values("member_id")


def safe_next(request, fallback):
    back = request.POST.get("next", "")
    return back if back and url_has_allowed_host_and_scheme(back, {request.get_host()}) else reverse(fallback)


# ---------------------------------------------------------------- Generic helpers
class TitledMixin(StaffRequiredMixin):
    title = ""
    success_message = ""
    # الحقل الذي يحصر هذه العناصر في فرع الموظف؛ None = مشتركة بين الفروع (الباقات، الكورسات...)
    branch_field = None

    def get_queryset(self):
        qs = super().get_queryset()
        return self.access.scope(qs, self.branch_field) if self.branch_field else qs

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if issubclass(self.get_form_class(), BranchMixin):
            kwargs["access"] = self.access
        return kwargs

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


class ScopedList(StaffRequiredMixin, ListView):
    branch_field = None

    def get_queryset(self):
        qs = super().get_queryset()
        return self.access.scope(qs, self.branch_field) if self.branch_field else qs


# ---------------------------------------------------------------- اختيار الفرع (للمالك)
class PickBranchView(StaffRequiredMixin, View):
    def post(self, request):
        if request.access.is_owner:
            branch = Branch.objects.filter(pk=request.POST.get("branch") or 0, is_active=True).first()
            request.session[SESSION_KEY] = branch.pk if branch else None
        return redirect(safe_next(request, "dashboard"))


# ---------------------------------------------------------------- Dashboard
class DashboardView(StaffRequiredMixin, TemplateView):
    template_name = "gym/dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        a = self.access
        today = timezone.localdate()
        month_start = today.replace(day=1)
        members = a.scope(Member.objects.all())
        payments = a.scope(Payment.objects.all(), "member__branch")
        attendance = a.scope(Attendance.objects.all())

        expiring = (
            a.scope(Subscription.objects.select_related("member", "plan"), "member__branch")
            .filter(end_date__gte=today, end_date__lte=today + timedelta(days=7))
            .exclude(member__subscriptions__start_date__gt=today)  # لم يجدد بعد
            .order_by("end_date")
        )

        six_months_ago = (month_start - timedelta(days=150)).replace(day=1)
        monthly = list(
            payments.filter(paid_on__gte=six_months_ago)
            .annotate(m=TruncMonth("paid_on")).values("m")
            .annotate(total=Sum("amount")).order_by("m")
        )
        peak = max((r["total"] for r in monthly), default=0) or 1
        for r in monthly:
            r["pct"] = int(r["total"] * 100 / peak)

        ctx.update(
            total_members=members.count(),
            active_members=members.filter(id__in=active_member_ids(today)).count(),
            today_checkins=attendance.filter(check_in__date=today).count(),
            inside_now=attendance.filter(check_in__date=today, check_out__isnull=True).count(),
            month_revenue=payments.filter(paid_on__gte=month_start).aggregate(s=Sum("amount"))["s"] or 0,
            expiring=expiring[:10],
            recent_payments=payments.select_related("member")[:6],
            today_classes=a.scope(GymClass.objects.filter(day_of_week=today.weekday())).select_related("trainer"),
            monthly=monthly,
            trainers_count=a.scope(Trainer.objects.filter(is_active=True)).count(),
            password_requests=a.scope(PasswordRequest.objects.filter(handled_at__isnull=True), "member__branch")
            .select_related("member", "member__branch")[:10],
            new_from_app=members.filter(source="app", joined_on__gte=today - timedelta(days=7)).order_by("-id")[:8],
        )
        if a.is_owner and a.branch is None:
            ctx["branch_rows"] = self.compare_branches(today, month_start)
        return ctx

    def compare_branches(self, today, month_start):
        """واجهة المالك: كل فرع في سطر."""
        rows = []
        for b in Branch.objects.filter(is_active=True):
            rows.append({
                "branch": b,
                "members": b.members.count(),
                "active": b.members.filter(id__in=active_member_ids(today)).count(),
                "inside": b.attendances.filter(check_in__date=today, check_out__isnull=True).count(),
                "visits": b.attendances.filter(check_in__date=today).count(),
                "revenue": Payment.objects.filter(member__branch=b, paid_on__gte=month_start).aggregate(s=Sum("amount"))["s"] or 0,
                "staff": b.staff.filter(user__is_active=True).count(),
            })
        return rows


# ---------------------------------------------------------------- Members
class MemberListView(ScopedList):
    model = Member
    template_name = "gym/member_list.html"
    paginate_by = 20
    perm = "members_view"
    branch_field = "branch"

    def get_queryset(self):
        qs = super().get_queryset().select_related("trainer", "branch").prefetch_related("subscriptions__plan")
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
        elif status == "app":
            qs = qs.filter(source="app")
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["q"] = self.request.GET.get("q", "")
        ctx["status"] = self.request.GET.get("status", "")
        return ctx


class MemberDetailView(StaffRequiredMixin, DetailView):
    model = Member
    template_name = "gym/member_detail.html"
    perm = "members_view"

    def get_queryset(self):
        return self.access.scope(Member.objects.select_related("user", "branch", "trainer"))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        m = self.object
        ctx["subscriptions"] = m.subscriptions.select_related("plan").prefetch_related("payments")
        ctx["payments"] = m.payments.select_related("subscription__plan", "created_by__staff")[:20]
        ctx["attendances"] = m.attendances.select_related("branch")[:15]
        ctx["visits_month"] = m.attendances.filter(check_in__date__gte=timezone.localdate().replace(day=1)).count()
        ctx["balance"] = sum((s.balance for s in ctx["subscriptions"]), Decimal(0))
        ctx["mandate"] = m.active_mandate
        last = m.tokens.order_by("-created_at").first()
        ctx["account"] = {
            "last_app_login": last.created_at if last else None,
            "sessions": m.tokens.count(),
            "request": m.password_requests.filter(handled_at__isnull=True).first(),
            "last_reset": m.password_requests.filter(handled_at__isnull=False).select_related("handled_by__staff").first(),
        }
        return ctx


class MemberCreateView(BaseCreate):
    model = Member
    form_class = MemberForm
    title = "إضافة عضو جديد"
    success_message = "تمت إضافة العضو."
    perm = "members_edit"

    def get_success_url(self):
        if self.access.has("subscriptions_add"):
            return reverse("subscription_add") + f"?member={self.object.pk}"
        return reverse("member_detail", args=[self.object.pk])


class MemberUpdateView(BaseUpdate):
    model = Member
    form_class = MemberForm
    title = "تعديل بيانات العضو"
    success_message = "تم حفظ التعديلات."
    perm = "members_edit"
    branch_field = "branch"

    def get_success_url(self):
        return reverse("member_detail", args=[self.object.pk])


class MemberAccountView(StaffRequiredMixin, View):
    """حساب التطبيق: إنشاؤه، أو كلمة مرور جديدة لمن نسيها، أو إيقافه وإعادته. الكلمة تظهر مرة واحدة فقط.

    كلمات المرور تُحفظ مشفّرة فلا أحد يستطيع قراءتها؛ من نسي كلمته يأخذ كلمة جديدة.
    """

    perm = "members_account"

    @transaction.atomic
    def post(self, request, pk):
        member = get_object_or_404(request.access.scope(Member.objects.select_related("user")), pk=pk)
        action = request.POST.get("action", "password")
        if action in ("disable", "enable"):
            if member.user:
                member.user.is_active = action == "enable"
                member.user.save(update_fields=["is_active"])
                if action == "disable":
                    member.tokens.all().delete()
                messages.success(request, "تم إيقاف حساب التطبيق." if action == "disable" else "تم تفعيل حساب التطبيق.")
            return redirect("member_detail", pk=pk)

        password = new_password()
        User = get_user_model()
        if member.user is None:
            if User.objects.filter(username=member.phone).exists():
                messages.error(request, "رقم الهاتف مستخدم كاسم حساب آخر.")
                return redirect("member_detail", pk=pk)
            member.user = User.objects.create_user(member.phone, password=password)
            member.save(update_fields=["user"])
        else:
            member.user.set_password(password)
            member.user.is_active = True
            member.user.save(update_fields=["password", "is_active"])
            member.tokens.all().delete()
        member.password_requests.filter(handled_at__isnull=True).update(handled_at=timezone.now(), handled_by=request.user)
        messages.success(request, f"حساب التطبيق: الهاتف {member.phone} وكلمة المرور {password} — أعطِها للعضو الآن، لن تظهر مجدداً.")
        return redirect("member_detail", pk=pk)


class MemberDeleteView(BaseDelete):
    model = Member
    title = "حذف عضو"
    success_url = reverse_lazy("member_list")
    perm = "members_delete"
    branch_field = "branch"


# ---------------------------------------------------------------- Plans (مشتركة بين الفروع)
class PlanListView(StaffRequiredMixin, ListView):
    template_name = "gym/plan_list.html"
    queryset = Plan.objects.annotate(subs=Count("subscriptions")).prefetch_related("features")


class PlanCreateView(BaseCreate):
    model = Plan
    form_class = PlanForm
    title = "إضافة باقة"
    success_message = "تمت إضافة الباقة."
    success_url = reverse_lazy("plan_list")
    perm = "plans_edit"


class PlanUpdateView(BaseUpdate):
    model = Plan
    form_class = PlanForm
    title = "تعديل باقة"
    success_message = "تم حفظ الباقة."
    success_url = reverse_lazy("plan_list")
    perm = "plans_edit"


class PlanDeleteView(BaseDelete):
    model = Plan
    title = "حذف باقة"
    success_url = reverse_lazy("plan_list")
    perm = "plans_edit"

    def form_valid(self, form):
        if self.object.subscriptions.exists():
            messages.error(self.request, "لا يمكن حذف باقة مرتبطة باشتراكات؛ يمكنك تعطيلها بدلاً من ذلك.")
            return redirect("plan_list")
        return super().form_valid(form)


# ---------------------------------------------------------------- Trainers
class TrainerListView(ScopedList):
    template_name = "gym/trainer_list.html"
    branch_field = "branch"
    queryset = Trainer.objects.select_related("branch").annotate(
        members_count=Count("members", distinct=True), classes_count=Count("classes", distinct=True))


class TrainerCreateView(BaseCreate):
    model = Trainer
    form_class = TrainerForm
    title = "إضافة مدرّب"
    success_message = "تمت إضافة المدرّب."
    success_url = reverse_lazy("trainer_list")
    perm = "trainers_edit"


class TrainerUpdateView(BaseUpdate):
    model = Trainer
    form_class = TrainerForm
    title = "تعديل مدرّب"
    success_message = "تم حفظ بيانات المدرّب."
    success_url = reverse_lazy("trainer_list")
    perm = "trainers_edit"
    branch_field = "branch"


class TrainerDeleteView(BaseDelete):
    model = Trainer
    title = "حذف مدرّب"
    success_url = reverse_lazy("trainer_list")
    perm = "trainers_edit"
    branch_field = "branch"


# ---------------------------------------------------------------- Subscriptions
class SubscriptionListView(ScopedList):
    template_name = "gym/subscription_list.html"
    paginate_by = 25
    branch_field = "member__branch"
    model = Subscription

    def get_queryset(self):
        qs = super().get_queryset().select_related("member", "plan").prefetch_related("payments")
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
    perm = "subscriptions_add"

    def get_initial(self):
        initial = super().get_initial()
        member_id = self.request.GET.get("member")
        if member_id:
            member = get_object_or_404(self.access.scope(Member.objects.all()), pk=member_id)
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
                member=sub.member, subscription=sub, amount=paid, created_by=self.request.user,
                method=form.cleaned_data["method"], note=f"اشتراك {sub.plan.name}",
            )
        messages.success(self.request, f"تم تسجيل الاشتراك حتى {sub.end_date:%Y-%m-%d}.")
        return redirect("member_detail", pk=sub.member_id)


class SubscriptionDeleteView(BaseDelete):
    model = Subscription
    title = "حذف اشتراك"
    success_url = reverse_lazy("subscription_list")
    perm = "subscriptions_delete"
    branch_field = "member__branch"


# ---------------------------------------------------------------- Payments
class PaymentListView(ScopedList):
    template_name = "gym/payment_list.html"
    paginate_by = 30
    perm = "payments_view"
    branch_field = "member__branch"
    model = Payment

    def get_queryset(self):
        qs = super().get_queryset().select_related("member", "subscription__plan", "created_by__staff")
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
    perm = "payments_add"

    def get_initial(self):
        initial = super().get_initial()
        if self.request.GET.get("member"):
            initial["member"] = get_object_or_404(self.access.scope(Member.objects.all()), pk=self.request.GET["member"])
        if self.request.GET.get("subscription"):
            sub = get_object_or_404(self.access.scope(Subscription.objects.all(), "member__branch"), pk=self.request.GET["subscription"])
            initial["subscription"] = sub
            initial["member"] = sub.member
            initial["amount"] = max(sub.balance, 0)
        return initial

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("member_detail", args=[self.object.member_id])


class PaymentDeleteView(BaseDelete):
    model = Payment
    title = "حذف دفعة"
    success_url = reverse_lazy("payment_list")
    perm = "payments_delete"
    branch_field = "member__branch"


# ---------------------------------------------------------------- Attendance
class CheckInView(StaffRequiredMixin, View):
    """تسجيل الدخول من الاستقبال. الاشتراك يفتح كل الفروع، فيُبحث عن العضو في كل الفروع
    بالهاتف أو الرقم فقط، والزيارة تُسجَّل في فرع الموظف."""

    template_name = "gym/checkin.html"
    perm = "checkin"

    def context(self, form):
        today = timezone.localdate()
        return {
            "form": form,
            "today": self.access.scope(Attendance.objects.filter(check_in__date=today)).select_related("member", "member__branch"),
        }

    def get(self, request):
        return render(request, self.template_name, self.context(CheckInForm()))

    def post(self, request):
        form = CheckInForm(request.POST)
        if request.access.branch is None:
            messages.error(request, "اختر الفرع من أعلى الصفحة أولاً.")
            return redirect("checkin")
        if form.is_valid():
            q = form.cleaned_data["query"].strip()
            cond = Q(phone=q)
            if q.isdigit():
                cond |= Q(pk=int(q))
            member = Member.objects.filter(cond).select_related("branch").first()
            if not member:
                messages.error(request, "لا يوجد عضو بهذا الرقم.")
            elif member.open_attendance:
                messages.warning(request, f"{member} مسجّل دخوله مسبقاً.")
            else:
                sub = member.current_subscription
                Attendance.objects.create(member=member, branch=request.access.branch)
                guest = f" (من {member.branch})" if member.branch_id and member.branch_id != request.access.branch.pk else ""
                if sub:
                    messages.success(request, f"أهلاً {member}{guest}! متبقٍ على اشتراكه {sub.days_left} يوم.")
                else:
                    messages.warning(request, f"تم تسجيل دخول {member}{guest} — تنبيه: لا يوجد اشتراك ساري!")
            return redirect("checkin")
        return render(request, self.template_name, self.context(form))


class CheckOutView(StaffRequiredMixin, View):
    perm = "checkin"

    def post(self, request, pk):
        att = get_object_or_404(request.access.scope(Attendance.objects.all()), pk=pk, check_out__isnull=True)
        att.check_out = timezone.now()
        att.save(update_fields=["check_out"])
        messages.info(request, f"تم تسجيل خروج {att.member}.")
        return redirect(safe_next(request, "checkin"))


class AttendanceListView(ScopedList):
    template_name = "gym/attendance_list.html"
    paginate_by = 50
    perm = "checkin"
    branch_field = "branch"
    model = Attendance

    def get_queryset(self):
        qs = super().get_queryset().select_related("member", "branch")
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
        classes = self.access.scope(GymClass.objects.select_related("trainer", "branch")).annotate(n=Count("members"))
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
    perm = "classes_edit"


class ClassUpdateView(BaseUpdate):
    model = GymClass
    form_class = GymClassForm
    title = "تعديل حصة"
    success_message = "تم حفظ الحصة."
    success_url = reverse_lazy("class_list")
    perm = "classes_edit"
    branch_field = "branch"


class ClassDeleteView(BaseDelete):
    model = GymClass
    title = "حذف حصة"
    success_url = reverse_lazy("class_list")
    perm = "classes_edit"
    branch_field = "branch"


# ---------------------------------------------------------------- الخصائص (مشتركة)
class FeatureListView(StaffRequiredMixin, ListView):
    template_name = "gym/feature_list.html"
    queryset = Feature.objects.prefetch_related("plans", "doors")


class FeatureCreateView(BaseCreate):
    model = Feature
    form_class = FeatureForm
    title = "إضافة خاصية"
    success_message = "تمت إضافة الخاصية."
    success_url = reverse_lazy("feature_list")
    perm = "features_edit"


class FeatureUpdateView(BaseUpdate):
    model = Feature
    form_class = FeatureForm
    title = "تعديل خاصية"
    success_message = "تم حفظ الخاصية."
    success_url = reverse_lazy("feature_list")
    perm = "features_edit"


class FeatureDeleteView(BaseDelete):
    model = Feature
    title = "حذف خاصية"
    success_url = reverse_lazy("feature_list")
    perm = "features_edit"


# ---------------------------------------------------------------- الأبواب
class GateView(StaffRequiredMixin, TemplateView):
    """شاشة الباب: تبقى مفتوحة على جهاز عند المدخل وتمسح رموز الأعضاء."""

    template_name = "gym/gate.html"
    perm = "checkin"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["doors"] = self.access.scope(Door.objects.filter(is_active=True).select_related("branch"))
        return ctx

    def post(self, request):
        door = get_object_or_404(request.access.scope(Door.objects.all()), pk=request.POST.get("door"), is_active=True)
        return JsonResponse(access.scan(door, request.POST.get("token", "")))


class DoorListView(ScopedList):
    """مفاتيح أجهزة الأبواب سرية: لمن يدير الأبواب فقط."""

    template_name = "gym/door_list.html"
    perm = "doors_edit"
    branch_field = "branch"
    queryset = Door.objects.select_related("feature", "branch")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["logs"] = self.access.scope(AccessLog.objects.select_related("door", "member"), "door__branch")[:30]
        ctx["scan_url"] = self.request.build_absolute_uri(reverse("door_scan"))
        return ctx


class DoorCreateView(BaseCreate):
    model = Door
    form_class = DoorForm
    title = "إضافة باب"
    success_message = "تمت إضافة الباب."
    success_url = reverse_lazy("door_list")
    perm = "doors_edit"


class DoorUpdateView(BaseUpdate):
    model = Door
    form_class = DoorForm
    title = "تعديل باب"
    success_message = "تم حفظ الباب."
    success_url = reverse_lazy("door_list")
    perm = "doors_edit"
    branch_field = "branch"


class DoorDeleteView(BaseDelete):
    model = Door
    title = "حذف باب"
    success_url = reverse_lazy("door_list")
    perm = "doors_edit"
    branch_field = "branch"


# ---------------------------------------------------------------- الكورسات (مشتركة)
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
    perm = "courses_edit"

    def get_success_url(self):
        return reverse("course_detail", args=[self.object.pk])


class CourseUpdateView(BaseUpdate):
    model = Course
    form_class = CourseForm
    title = "تعديل كورس"
    success_message = "تم حفظ الكورس."
    perm = "courses_edit"

    def get_success_url(self):
        return reverse("course_detail", args=[self.object.pk])


class CourseDeleteView(BaseDelete):
    model = Course
    title = "حذف كورس"
    success_url = reverse_lazy("course_list")
    perm = "courses_edit"


class ExerciseCreateView(BaseCreate):
    model = Exercise
    form_class = ExerciseForm
    title = "إضافة تمرين"
    success_message = "تمت إضافة التمرين."
    perm = "courses_edit"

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
    perm = "courses_edit"

    def get_success_url(self):
        return reverse("course_detail", args=[self.object.course_id])


class ExerciseDeleteView(BaseDelete):
    model = Exercise
    title = "حذف تمرين"
    perm = "courses_edit"

    def get_success_url(self):
        return reverse("course_detail", args=[self.object.course_id])


# ---------------------------------------------------------------- الفروع (المالك)
class BranchListView(StaffRequiredMixin, ListView):
    template_name = "gym/branch_list.html"
    perm = "branches_manage"
    queryset = Branch.objects.annotate(
        members_count=Count("members", distinct=True), staff_count=Count("staff", distinct=True),
        doors_count=Count("doors", distinct=True))


class BranchCreateView(BaseCreate):
    model = Branch
    form_class = BranchForm
    title = "إضافة فرع"
    success_message = "تمت إضافة الفرع. أضف له مديراً وباباً رئيسياً."
    success_url = reverse_lazy("branch_list")
    perm = "branches_manage"


class BranchUpdateView(BaseUpdate):
    model = Branch
    form_class = BranchForm
    title = "تعديل فرع"
    success_message = "تم حفظ الفرع."
    success_url = reverse_lazy("branch_list")
    perm = "branches_manage"


# ---------------------------------------------------------------- الموظفون
PERM_LABELS = [
    ("members_view", "رؤية الأعضاء"), ("members_edit", "إضافة الأعضاء وتعديلهم"), ("members_account", "كلمات مرور تطبيق الأعضاء"),
    ("subscriptions_add", "تسجيل الاشتراكات"), ("payments_add", "تسجيل الدفعات"), ("checkin", "الدخول والحضور وشاشة الباب"),
    ("payments_view", "رؤية المدفوعات والإيرادات"), ("classes_edit", "جدول الحصص"), ("courses_edit", "الكورسات"),
    ("members_delete", "حذف الأعضاء"), ("payments_delete", "حذف الدفعات"), ("subscriptions_delete", "حذف الاشتراكات"),
    ("trainers_edit", "المدرّبون"), ("doors_edit", "الأبواب ومفاتيحها"), ("staff_manage", "الموظفون"),
    ("plans_edit", "الباقات"), ("features_edit", "خصائص الباقات"), ("branches_manage", "الفروع"),
]


class StaffQuerysetMixin:
    """المالك يدير كل الموظفين (أو موظفي الفرع المختار)؛ مدير الفرع يدير من هم دونه في فرعه فقط."""

    def staff_queryset(self):
        qs = self.access.scope(Staff.objects.select_related("user", "branch"))
        if not self.access.is_owner:
            qs = qs.filter(role__in=CAN_ADD.get(self.access.role, []))
        return qs


class StaffListView(StaffQuerysetMixin, StaffRequiredMixin, ListView):
    template_name = "gym/staff_list.html"
    perm = "staff_manage"

    def get_queryset(self):
        qs = Staff.objects.select_related("user", "branch")
        # المالكون بلا فرع: يظهرون لمالك فقط
        qs = qs.filter(Q(branch=self.access.branch) | Q(branch__isnull=True)) if self.access.branch else qs
        if not self.access.is_owner:
            qs = qs.exclude(role=Staff.OWNER)
        return qs.order_by("branch_id", "role", "full_name")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["editable"] = set(self.staff_queryset().values_list("pk", flat=True))
        if self.access.is_owner:
            ctx["editable"] |= set(Staff.objects.filter(role=Staff.OWNER).values_list("pk", flat=True))
        ctx["roles"] = Staff.ROLES
        ctx["matrix"] = [(label, [code in (ALL if role == Staff.OWNER else PERMS.get(role, set())) for role, _ in Staff.ROLES])
                         for code, label in PERM_LABELS]
        return ctx


class StaffCreateView(BaseCreate):
    model = Staff
    form_class = StaffForm
    title = "إضافة موظف"
    success_url = reverse_lazy("staff_list")
    perm = "staff_manage"

    @transaction.atomic
    def form_valid(self, form):
        password = new_password()
        user = get_user_model().objects.create_user(form.cleaned_data["username"], password=password, is_staff=True)
        form.instance.user = user
        staff = form.save()
        messages.success(self.request, f"تمت إضافة {staff.full_name}. اسم المستخدم {user.username} وكلمة المرور {password} — "
                                       "أعطِه إياها الآن، لن تظهر مجدداً.")
        return redirect("staff_list")


class StaffEditable(StaffQuerysetMixin):
    def editable_staff(self):
        qs = self.staff_queryset()
        if self.access.is_owner:
            qs = qs | Staff.objects.filter(role=Staff.OWNER)
        return qs


class StaffUpdateView(StaffEditable, BaseUpdate):
    model = Staff
    form_class = StaffForm
    title = "تعديل موظف"
    success_message = "تم حفظ بيانات الموظف."
    success_url = reverse_lazy("staff_list")
    perm = "staff_manage"

    def get_queryset(self):
        return self.editable_staff()

    def form_valid(self, form):
        if form.instance.user_id == self.request.user.pk and form.instance.role != Staff.OWNER:
            messages.error(self.request, "لا يمكنك إزالة صلاحية المالك عن نفسك.")
            return redirect("staff_list")
        user = form.instance.user
        if user.username != form.cleaned_data["username"]:
            user.username = form.cleaned_data["username"]
            user.save(update_fields=["username"])
        return super().form_valid(form)


class StaffAccountView(StaffEditable, StaffRequiredMixin, View):
    """كلمة مرور جديدة لموظف، أو إيقاف حسابه وإعادته."""

    perm = "staff_manage"

    def post(self, request, pk):
        staff = self.editable_staff().filter(pk=pk).first()
        if staff is None:
            raise Http404
        user = staff.user
        action = request.POST.get("action", "password")
        if user.pk == request.user.pk and action == "disable":
            messages.error(request, "لا يمكنك إيقاف حسابك.")
        elif action in ("disable", "enable"):
            user.is_active = action == "enable"
            user.save(update_fields=["is_active"])
            messages.success(request, f"تم {'تفعيل' if user.is_active else 'إيقاف'} حساب {staff.full_name}.")
        else:
            password = new_password()
            user.set_password(password)
            user.save(update_fields=["password"])
            messages.success(request, f"كلمة مرور {staff.full_name} الجديدة: {password} — لن تظهر مجدداً.")
        return redirect("staff_list")
