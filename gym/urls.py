from django.urls import path

from . import api
from . import views as v

urlpatterns = [
    path("", v.DashboardView.as_view(), name="dashboard"),

    path("members/", v.MemberListView.as_view(), name="member_list"),
    path("members/add/", v.MemberCreateView.as_view(), name="member_add"),
    path("members/<int:pk>/", v.MemberDetailView.as_view(), name="member_detail"),
    path("members/<int:pk>/edit/", v.MemberUpdateView.as_view(), name="member_edit"),
    path("members/<int:pk>/account/", v.MemberAccountView.as_view(), name="member_account"),
    path("members/<int:pk>/delete/", v.MemberDeleteView.as_view(), name="member_delete"),

    path("plans/", v.PlanListView.as_view(), name="plan_list"),
    path("plans/add/", v.PlanCreateView.as_view(), name="plan_add"),
    path("plans/<int:pk>/edit/", v.PlanUpdateView.as_view(), name="plan_edit"),
    path("plans/<int:pk>/delete/", v.PlanDeleteView.as_view(), name="plan_delete"),

    path("trainers/", v.TrainerListView.as_view(), name="trainer_list"),
    path("trainers/add/", v.TrainerCreateView.as_view(), name="trainer_add"),
    path("trainers/<int:pk>/edit/", v.TrainerUpdateView.as_view(), name="trainer_edit"),
    path("trainers/<int:pk>/delete/", v.TrainerDeleteView.as_view(), name="trainer_delete"),

    path("subscriptions/", v.SubscriptionListView.as_view(), name="subscription_list"),
    path("subscriptions/add/", v.SubscriptionCreateView.as_view(), name="subscription_add"),
    path("subscriptions/<int:pk>/delete/", v.SubscriptionDeleteView.as_view(), name="subscription_delete"),

    path("payments/", v.PaymentListView.as_view(), name="payment_list"),
    path("payments/add/", v.PaymentCreateView.as_view(), name="payment_add"),
    path("payments/<int:pk>/delete/", v.PaymentDeleteView.as_view(), name="payment_delete"),

    path("checkin/", v.CheckInView.as_view(), name="checkin"),
    path("checkout/<int:pk>/", v.CheckOutView.as_view(), name="checkout"),
    path("attendance/", v.AttendanceListView.as_view(), name="attendance_list"),

    path("classes/", v.ClassScheduleView.as_view(), name="class_list"),
    path("classes/add/", v.ClassCreateView.as_view(), name="class_add"),
    path("classes/<int:pk>/edit/", v.ClassUpdateView.as_view(), name="class_edit"),
    path("classes/<int:pk>/delete/", v.ClassDeleteView.as_view(), name="class_delete"),

    path("features/", v.FeatureListView.as_view(), name="feature_list"),
    path("features/add/", v.FeatureCreateView.as_view(), name="feature_add"),
    path("features/<int:pk>/edit/", v.FeatureUpdateView.as_view(), name="feature_edit"),
    path("features/<int:pk>/delete/", v.FeatureDeleteView.as_view(), name="feature_delete"),

    path("gate/", v.GateView.as_view(), name="gate"),
    path("doors/", v.DoorListView.as_view(), name="door_list"),
    path("doors/add/", v.DoorCreateView.as_view(), name="door_add"),
    path("doors/<int:pk>/edit/", v.DoorUpdateView.as_view(), name="door_edit"),
    path("doors/<int:pk>/delete/", v.DoorDeleteView.as_view(), name="door_delete"),

    path("courses/", v.CourseListView.as_view(), name="course_list"),
    path("courses/add/", v.CourseCreateView.as_view(), name="course_add"),
    path("courses/<int:pk>/", v.CourseDetailView.as_view(), name="course_detail"),
    path("courses/<int:pk>/edit/", v.CourseUpdateView.as_view(), name="course_edit"),
    path("courses/<int:pk>/delete/", v.CourseDeleteView.as_view(), name="course_delete"),
    path("courses/<int:course>/exercises/add/", v.ExerciseCreateView.as_view(), name="exercise_add"),
    path("exercises/<int:pk>/edit/", v.ExerciseUpdateView.as_view(), name="exercise_edit"),
    path("exercises/<int:pk>/delete/", v.ExerciseDeleteView.as_view(), name="exercise_delete"),

    path("branches/", v.BranchListView.as_view(), name="branch_list"),
    path("branches/add/", v.BranchCreateView.as_view(), name="branch_add"),
    path("branches/<int:pk>/edit/", v.BranchUpdateView.as_view(), name="branch_edit"),
    path("branches/pick/", v.PickBranchView.as_view(), name="branch_pick"),

    path("staff/", v.StaffListView.as_view(), name="staff_list"),
    path("staff/add/", v.StaffCreateView.as_view(), name="staff_add"),
    path("staff/<int:pk>/edit/", v.StaffUpdateView.as_view(), name="staff_edit"),
    path("staff/<int:pk>/account/", v.StaffAccountView.as_view(), name="staff_account"),

    # تطبيق العضو (mobile/)
    path("api/v1/branches", api.branches),
    path("api/v1/register", api.register),
    path("api/v1/forgot", api.forgot),
    path("api/v1/login", api.login),
    path("api/v1/logout", api.logout),
    path("api/v1/password", api.password),
    path("api/v1/home", api.home),
    path("api/v1/qr", api.qr),
    path("api/v1/subscription", api.subscription),
    path("api/v1/payments", api.payments),
    path("api/v1/pay", api.pay),
    path("api/v1/charges/<int:pk>", api.charge),
    path("api/v1/autopay", api.autopay),
    path("api/v1/autopay/<int:pk>", api.mandate),
    path("api/v1/autopay/<int:pk>/stop", api.autopay_stop),
    path("api/v1/courses", api.courses),
    path("api/v1/courses/<int:pk>", api.course),

    # أجهزة الأبواب وترياق بنك
    path("api/door/scan/", api.door_scan, name="door_scan"),
    path("api/teryaq/webhook/", api.teryaq_webhook, name="teryaq_webhook"),
]
