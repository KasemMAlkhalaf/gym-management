from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

from .roles import Access


class StaffRequiredMixin(LoginRequiredMixin):
    """صفحات الإدارة للموظفين فقط. perm = الصلاحية المطلوبة للصفحة (فارغة = أي موظف).

    حسابات الأعضاء تعمل في التطبيق وحده.
    """

    perm = None

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            request.access = Access(request)
            if not request.access.allowed or (self.perm and not request.access.has(self.perm)):
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    @property
    def access(self):
        return self.request.access


def access_context(request):
    """يعطي القوالب access (الدور والصلاحيات والفرع) في كل صفحة من صفحات الإدارة."""
    access = getattr(request, "access", None)
    if access is None:
        return {}
    ctx = {"access": access}
    if access.is_owner:
        from .models import Branch
        ctx["all_branches"] = Branch.objects.filter(is_active=True)
    return ctx
