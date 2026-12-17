"""الصلاحيات والفروع في لوحة الإدارة.

المالك يرى كل الفروع ويختار فرعاً من أعلى الصفحة أو «كل الفروع». مدير الفرع ومدير الصالة وموظف
الاستقبال يرون فرعهم فقط: كل قائمة تمر من scope() وكل صفحة عنصر تبحث فيه، فرابط عنصر من فرع آخر
يعطي 404.
"""
from .models import Branch, Staff

# ما يستطيعه كل دور. المالك يستطيع كل شيء.
PERMS = {
    Staff.MANAGER: {
        "members_view", "members_edit", "members_delete", "members_account",
        "subscriptions_add", "subscriptions_delete",
        "payments_view", "payments_add", "payments_delete",
        "checkin", "classes_edit", "trainers_edit", "courses_edit", "doors_edit", "staff_manage",
    },
    Staff.FLOOR: {
        "members_view", "members_edit", "members_account", "subscriptions_add",
        "payments_view", "payments_add", "checkin", "classes_edit", "courses_edit",
    },
    Staff.RECEPTION: {
        "members_view", "members_edit", "members_account", "subscriptions_add", "payments_add", "checkin",
    },
}

# كل الصلاحيات، مع ما يخص المالك وحده: الفروع والباقات والخصائص
ALL = set().union(*PERMS.values()) | {"branches_manage", "plans_edit", "features_edit"}

# من يضيف من: المالك يضيف أي دور، ومدير الفرع يضيف مدير صالة وموظف استقبال في فرعه
CAN_ADD = {
    Staff.OWNER: [Staff.OWNER, Staff.MANAGER, Staff.FLOOR, Staff.RECEPTION],
    Staff.MANAGER: [Staff.FLOOR, Staff.RECEPTION],
}

SESSION_KEY = "gym-branch"


class Can:
    """في القوالب: {% if access.can.payments_delete %}."""

    def __init__(self, perms):
        self._perms = perms

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return name in self._perms


class Access:
    def __init__(self, request):
        user = request.user
        self.staff = getattr(user, "staff", None) if user.is_authenticated else None
        if self.staff is None and user.is_authenticated and user.is_superuser:
            self.role = Staff.OWNER  # حساب الخادم الأول قبل أن يكون له ملف موظف
        else:
            self.role = self.staff.role if self.staff else None
        self.allowed = self.role is not None and user.is_active
        self.is_owner = self.role == Staff.OWNER
        self.perms = ALL if self.is_owner else PERMS.get(self.role, set())
        self.can = Can(self.perms)
        if self.is_owner:
            picked = request.session.get(SESSION_KEY)
            self.branch = Branch.objects.filter(pk=picked).first() if picked else None
        else:
            self.branch = self.staff.branch if self.staff else None
            if self.branch is None:
                self.allowed = False  # موظف بلا فرع لا يرى شيئاً، حتى لا يرى كل الفروع خطأً
        self.name = self.staff.full_name if self.staff else user.get_username()

    def has(self, perm):
        return perm in self.perms

    def scope(self, qs, field="branch"):
        """يحصر القائمة في الفرع الحالي. المالك على «كل الفروع» يرى الكل."""
        return qs.filter(**{field: self.branch}) if self.branch else qs

    @property
    def branches(self):
        """الفروع التي يختار منها في النماذج والقوائم."""
        qs = Branch.objects.filter(is_active=True)
        return qs.filter(pk=self.branch.pk) if self.branch else qs

    @property
    def addable_roles(self):
        return [r for r in Staff.ROLES if r[0] in CAN_ADD.get(self.role, [])]
