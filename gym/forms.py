from django import forms
from django.contrib.auth import get_user_model

from .models import Branch, Course, Door, Exercise, Feature, GymClass, Member, Payment, Plan, Staff, Subscription, Trainer


class BootstrapMixin:
    """يضيف أصناف Bootstrap إلى كل حقول النموذج."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, forms.CheckboxSelectMultiple):
                continue  # الفئة توضع على الإطار أيضاً وتفسده؛ التنسيق في style.css
            elif isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = "form-check-input"
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs["class"] = "form-select"
            else:
                w.attrs["class"] = "form-control"


class BranchMixin:
    """نماذج فيها حقل الفرع: الموظف يُحفظ في فرعه دون أن يرى الحقل، والمالك يختار الفرع.

    access يمرره العرض. ويحصر قوائم الأعضاء والمدربين في الفرع الحالي.
    """

    def __init__(self, *args, access=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.access = access
        if access is None:
            return
        if "branch" in self.fields:
            if access.branch:
                del self.fields["branch"]
            else:
                self.fields["branch"].queryset = Branch.objects.filter(is_active=True)
                self.fields["branch"].required = True
        for name, model in (("member", Member), ("trainer", Trainer), ("members", Member)):
            if name in self.fields:
                qs = self.fields[name].queryset
                self.fields[name].queryset = access.scope(qs)

    def save(self, commit=True):
        if self.access and self.access.branch and hasattr(self.instance, "branch_id") and not self.instance.branch_id:
            self.instance.branch = self.access.branch
        return super().save(commit)


DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
TIME = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class MemberForm(BranchMixin, BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Member
        fields = ["full_name", "phone", "branch", "gender", "birth_date", "address", "weight", "height", "trainer", "joined_on", "notes"]
        widgets = {"birth_date": DATE, "joined_on": DATE, "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trainer"].queryset = self.fields["trainer"].queryset.filter(is_active=True)


class PlanForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Plan
        fields = ["name", "duration_days", "price", "description", "features", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3}), "features": forms.CheckboxSelectMultiple}


class TrainerForm(BranchMixin, BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Trainer
        fields = ["full_name", "phone", "branch", "specialty", "salary", "hired_on", "is_active"]
        widgets = {"hired_on": DATE}


class SubscriptionForm(BranchMixin, BootstrapMixin, forms.ModelForm):
    paid_now = forms.DecimalField(
        label="المبلغ المدفوع الآن", required=False, min_value=0, max_digits=10, decimal_places=2,
        help_text="اتركه فارغاً لدفع كامل السعر، أو 0 للتسجيل دون دفع.",
    )
    method = forms.ChoiceField(label="طريقة الدفع", choices=Payment.MANUAL_METHODS)

    class Meta:
        model = Subscription
        fields = ["member", "plan", "start_date", "price"]
        widgets = {"start_date": DATE}
        help_texts = {"price": "اتركه فارغاً لاستخدام سعر الباقة."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["plan"].queryset = Plan.objects.filter(is_active=True)
        self.fields["price"].required = False


class PaymentForm(BranchMixin, BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["member", "subscription", "amount", "method", "paid_on", "note"]
        widgets = {"paid_on": DATE}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        member = self.initial.get("member") or self.data.get("member")
        qs = Subscription.objects.select_related("member", "plan")
        if self.access:
            qs = self.access.scope(qs, "member__branch")
        if member:
            qs = qs.filter(member_id=getattr(member, "pk", member))
        self.fields["subscription"].queryset = qs
        self.fields["method"].choices = Payment.MANUAL_METHODS

    def clean(self):
        data = super().clean()
        sub, member = data.get("subscription"), data.get("member")
        if sub and member and sub.member_id != member.pk:
            self.add_error("subscription", "هذا الاشتراك لا يخص العضو المحدد.")
        return data


class GymClassForm(BranchMixin, BootstrapMixin, forms.ModelForm):
    class Meta:
        model = GymClass
        fields = ["name", "branch", "trainer", "day_of_week", "start_time", "end_time", "capacity", "members"]
        widgets = {"start_time": TIME, "end_time": TIME, "members": forms.SelectMultiple(attrs={"size": 8})}

    def clean(self):
        data = super().clean()
        s, e = data.get("start_time"), data.get("end_time")
        if s and e and e <= s:
            self.add_error("end_time", "وقت الانتهاء يجب أن يكون بعد وقت البدء.")
        members, cap = data.get("members"), data.get("capacity")
        if members is not None and cap is not None and len(members) > cap:
            self.add_error("members", f"عدد المشتركين ({len(members)}) يتجاوز سعة الحصة ({cap}).")
        return data


class FeatureForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Feature
        fields = ["name", "icon", "description", "order"]


class DoorForm(BranchMixin, BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Door
        fields = ["name", "branch", "feature", "is_active"]


class CourseForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Course
        fields = ["title", "level", "trainer", "feature", "description", "order", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class ExerciseForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Exercise
        fields = ["name", "muscles", "equipment", "sets", "reps", "rest_seconds", "steps", "mistakes", "breathing",
                  "figure", "video_url", "order"]
        widgets = {"steps": forms.Textarea(attrs={"rows": 6}), "mistakes": forms.Textarea(attrs={"rows": 3})}


class CheckInForm(BootstrapMixin, forms.Form):
    query = forms.CharField(label="رقم الهاتف أو رقم العضو", max_length=50)


# ---------------------------------------------------------------- الفروع والموظفون
class BranchForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Branch
        fields = ["name", "address", "phone", "is_active"]


class StaffForm(BranchMixin, BootstrapMixin, forms.ModelForm):
    """إضافة موظف أو تعديله. كلمة المرور لا تُكتب هنا: النظام يولّدها ويعرضها مرة واحدة."""

    username = forms.CharField(label="اسم المستخدم", max_length=40, help_text="يدخل به لوحة الإدارة، بالإنكليزية دون مسافات.")

    class Meta:
        model = Staff
        fields = ["full_name", "username", "phone", "role", "branch"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = self.access.addable_roles if self.access else Staff.ROLES
        if self.instance.pk:
            self.fields["username"].initial = self.instance.user.username
        if "branch" in self.fields:
            self.fields["branch"].required = False

    def clean_username(self):
        name = self.cleaned_data["username"].strip()
        if not name.isascii() or not name.replace("_", "").replace(".", "").isalnum():
            raise forms.ValidationError("أحرف وأرقام إنكليزية فقط.")
        taken = get_user_model().objects.filter(username__iexact=name)
        if self.instance.pk:
            taken = taken.exclude(pk=self.instance.user_id)
        if taken.exists():
            raise forms.ValidationError("اسم المستخدم مستخدم.")
        return name

    def clean(self):
        data = super().clean()
        role = data.get("role")
        if "branch" in self.fields:
            if role == Staff.OWNER:
                data["branch"] = None
            elif role and not data.get("branch"):
                self.add_error("branch", "اختر فرع الموظف.")
        return data

    def save(self, commit=True):
        staff = self.instance
        if staff.role == Staff.OWNER:
            staff.branch = None
        elif self.access and self.access.branch:
            staff.branch = self.access.branch
        return forms.ModelForm.save(self, commit)
