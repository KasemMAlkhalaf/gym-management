from django import forms

from .models import Course, Door, Exercise, Feature, GymClass, Member, Payment, Plan, Subscription, Trainer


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


DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
TIME = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class MemberForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Member
        fields = ["full_name", "phone", "gender", "birth_date", "address", "weight", "height", "trainer", "joined_on", "notes"]
        widgets = {"birth_date": DATE, "joined_on": DATE, "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trainer"].queryset = Trainer.objects.filter(is_active=True)


class PlanForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Plan
        fields = ["name", "duration_days", "price", "description", "features", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3}), "features": forms.CheckboxSelectMultiple}


class TrainerForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Trainer
        fields = ["full_name", "phone", "specialty", "salary", "hired_on", "is_active"]
        widgets = {"hired_on": DATE}


class SubscriptionForm(BootstrapMixin, forms.ModelForm):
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


class PaymentForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["member", "subscription", "amount", "method", "paid_on", "note"]
        widgets = {"paid_on": DATE}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        member = self.initial.get("member") or self.data.get("member")
        qs = Subscription.objects.select_related("member", "plan")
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


class GymClassForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = GymClass
        fields = ["name", "trainer", "day_of_week", "start_time", "end_time", "capacity", "members"]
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


class DoorForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Door
        fields = ["name", "feature", "is_active"]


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
