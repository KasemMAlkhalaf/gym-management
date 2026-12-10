from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.DashboardView.as_view(), name="dashboard"),

    path("members/", v.MemberListView.as_view(), name="member_list"),
    path("members/add/", v.MemberCreateView.as_view(), name="member_add"),
    path("members/<int:pk>/", v.MemberDetailView.as_view(), name="member_detail"),
    path("members/<int:pk>/edit/", v.MemberUpdateView.as_view(), name="member_edit"),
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
]
