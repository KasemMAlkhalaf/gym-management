from django.contrib import admin

from .models import (
    AccessLog, Attendance, BankCharge, BankMandate, Branch, Course, Door, Exercise, Feature, GymClass, Member, PasswordRequest,
    Payment, Plan, Staff, Subscription, Trainer,
)

admin.site.site_header = "إدارة الصالة الرياضية"
admin.site.site_title = "الصالة الرياضية"


class SubscriptionInline(admin.TabularInline):
    model = Subscription
    extra = 0


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ["id", "full_name", "phone", "gender", "trainer", "joined_on"]
    search_fields = ["full_name", "phone"]
    list_filter = ["gender", "trainer"]
    inlines = [SubscriptionInline]


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ["name", "duration_days", "price", "is_active"]


@admin.register(Trainer)
class TrainerAdmin(admin.ModelAdmin):
    list_display = ["full_name", "phone", "specialty", "salary", "is_active"]


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ["member", "plan", "start_date", "end_date", "price"]
    list_filter = ["plan"]
    search_fields = ["member__full_name", "member__phone"]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["member", "amount", "method", "paid_on"]
    list_filter = ["method", "paid_on"]


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ["member", "check_in", "check_out"]
    list_filter = ["check_in"]


@admin.register(GymClass)
class GymClassAdmin(admin.ModelAdmin):
    list_display = ["name", "trainer", "day_of_week", "start_time", "end_time", "capacity"]
    filter_horizontal = ["members"]


admin.site.register([Feature, Door])


class ExerciseInline(admin.StackedInline):
    model = Exercise
    extra = 0


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ["title", "level", "feature", "is_active"]
    inlines = [ExerciseInline]


class ReadOnlyAdmin(admin.ModelAdmin):
    """سجلات يكتبها النظام فقط."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccessLog)
class AccessLogAdmin(ReadOnlyAdmin):
    list_display = ["at", "door", "member", "action", "message"]
    list_filter = ["door", "action"]


@admin.register(BankMandate)
class BankMandateAdmin(ReadOnlyAdmin):
    list_display = ["member", "plan", "max_amount", "status", "approved_on", "last_error"]
    list_filter = ["status"]


@admin.register(BankCharge)
class BankChargeAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "member", "amount", "status", "intent_id", "error"]
    list_filter = ["status"]


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ["name", "phone", "is_active"]


@admin.register(Staff)
class StaffAdmin(admin.ModelAdmin):
    list_display = ["full_name", "user", "role", "branch"]
    list_filter = ["role", "branch"]


@admin.register(PasswordRequest)
class PasswordRequestAdmin(admin.ModelAdmin):
    list_display = ["member", "created_at", "handled_at", "handled_by"]
