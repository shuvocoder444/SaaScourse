from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.courses import views as courses_views
from apps.payments import views as payments_views
from apps.tenants.views import download_academy_app, tenant_registration_view
from apps.users.views import universal_dashboard_view
from saascourse.views import (
    favicon_ico_view,
    manifest_json_view,
    offline_view,
    pwa_icon_svg_view,
    root_home_view,
    service_worker_view,
)
  
urlpatterns = [
    path("admin/", admin.site.urls),
    path("", root_home_view, name="home"),
    path("favicon.ico", favicon_ico_view, name="favicon_ico"),
    path("manifest.json", manifest_json_view, name="manifest_json"),
    path("sw.js", service_worker_view, name="service_worker"),
    path("offline/", offline_view, name="pwa_offline"),
    path("pwa-icon.svg", pwa_icon_svg_view, name="pwa_icon_svg"),
    path("app/", download_academy_app, name="app_shortcut"),
    path("dashboard/", universal_dashboard_view, name="dashboard"),
    # Dedicated Student Dashboard Section Routes
    path("dashboard/varsity-kha/", universal_dashboard_view, {"tab": "question_bank"}, name="dashboard_varsity_kha"),
    path("dashboard/question-bank/", universal_dashboard_view, {"tab": "question_bank"}, name="dashboard_question_bank"),
    path("dashboard/exams/", universal_dashboard_view, {"tab": "exams"}, name="dashboard_exams"),
    path("dashboard/admission/", universal_dashboard_view, {"tab": "admission"}, name="dashboard_admission"),
    path("dashboard/history/", universal_dashboard_view, {"tab": "history"}, name="dashboard_history"),
    path("dashboard/leaderboard/", universal_dashboard_view, {"tab": "leaderboard"}, name="dashboard_leaderboard"),
    path("dashboard/progress/", universal_dashboard_view, {"tab": "progress"}, name="dashboard_progress"),
    path("dashboard/premium/", universal_dashboard_view, {"tab": "premium"}, name="dashboard_premium"),
    path("dashboard/ai/", universal_dashboard_view, {"tab": "ai_tutor"}, name="dashboard_ai"),
    path("dashboard/profile/", universal_dashboard_view, {"tab": "profile"}, name="dashboard_profile"),
    path("dashboard/<str:tab_slug>/", universal_dashboard_view, name="dashboard_tab"),

    # Direct short URLs (aliases right after domain)
    path("varsity-kha/", universal_dashboard_view, {"tab": "question_bank"}, name="public_varsity_kha"),
    path("question-bank/", universal_dashboard_view, {"tab": "question_bank"}, name="public_question_bank"),
    path("admission/", universal_dashboard_view, {"tab": "admission"}, name="public_admission"),
    path("exams/", universal_dashboard_view, {"tab": "exams"}, name="dashboard_exams_root"),
    path("signup/", tenant_registration_view, name="signup"),
    # Direct Public Routes for Custom Navbar
    path("courses/", courses_views.course_list, name="courses"),
    path("mcq-tests/", courses_views.mcq_list_view, name="mcq_list"),
    path("books/", courses_views.book_list, name="books"),
    path("books/<str:slug>/", courses_views.book_detail, name="book_detail"),
    path("resources/", courses_views.resource_list, name="resources"),
    path(
        "resources/<str:slug>/download/",
        courses_views.resource_download,
        name="resource_download",
    ),
    path("blog/", courses_views.blog_list, name="blog"),
    path("blog/<str:slug>/", courses_views.blog_detail, name="blog_detail"),

    # Direct Public Routes for Exam Groups / Bundles right after domain
    path("exams/groups/<str:group_slug>/", courses_views.exam_group_detail_view, name="exam_group_detail"),
    path("exams/groups/<str:group_slug>/enroll/", courses_views.exam_group_enroll_view, name="exam_group_enroll"),

    # Direct Public Routes for Exams right after domain: domain.com/exams/<exam_slug>/
    path("exams/<str:exam_slug>/", courses_views.exam_take_view, name="exam_take"),
    path("exams/<str:exam_slug>/take/", courses_views.exam_take_view, name="exam_take_alias"),
    path("exams/<str:exam_slug>/submit/", courses_views.exam_submit_view, name="exam_submit"),
    path("exams/<str:exam_slug>/result/<int:attempt_id>/", courses_views.exam_result_view, name="exam_result"),
    path("exams/<str:exam_slug>/merit-list/", courses_views.exam_merit_list_view, name="exam_merit_list"),

    path("tenants/", include("apps.tenants.urls", namespace="tenants")),
    path("courses/", include("apps.courses.urls", namespace="courses")),
    path("payments/", include("apps.payments.urls", namespace="payments")),
    path("api/payment-webhook", payments_views.gateway_webhook, name="gateway_webhook_root_alias"),
    path("order-success", payments_views.payment_return_view, name="order_success_root_alias"),
    path("", include("apps.users.urls", namespace="users")),
]


if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
