from django.contrib import admin

from .models import Attendance, GymClass, Member, Payment, Plan, Subscription, Trainer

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
