from django.urls import path
from apps.users import views

app_name = "users"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("dashboard/", views.universal_dashboard_view, name="dashboard"),
    path("dashboard/varsity-kha/", views.universal_dashboard_view, {"tab": "question_bank"}, name="dashboard_varsity_kha"),
    path("dashboard/question-bank/", views.universal_dashboard_view, {"tab": "question_bank"}, name="dashboard_question_bank"),
    path("dashboard/exams/", views.universal_dashboard_view, {"tab": "exams"}, name="dashboard_exams"),
    path("dashboard/admission/", views.universal_dashboard_view, {"tab": "admission"}, name="dashboard_admission"),
    path("dashboard/<str:tab_slug>/", views.universal_dashboard_view, name="dashboard_tab"),
]
