from django.urls import path

from apps.courses import views

app_name = "courses"

urlpatterns = [
    path("", views.course_list, name="list"),
    path("manage/dashboard/", views.instructor_course_dashboard, name="manage_dashboard"),
    path("manage/set-session/", views.set_admin_session_view, name="set_admin_session"),
    path("manage/courses/create/", views.course_form_page_view, name="course_create"),
    path("manage/courses/<int:course_id>/edit/", views.course_form_page_view, name="course_edit"),
    path("manage/courses/<int:course_id>/curriculum/", views.course_curriculum_builder, name="course_curriculum"),
    path("manage/students/admit/", views.student_admit_page_view, name="student_admit"),
    path("api/ai-support-chat/", views.ai_support_chat_api, name="ai_support_chat_api"),
    path("api/live-chat/poll/", views.live_chat_poll_api, name="live_chat_poll_api"),
    path("manage/exams/", views.manage_exams_view, name="manage_exams"),
    path("manage/exams/create/", views.exam_form_page_view, name="exam_create"),
    path("manage/exams/<int:exam_id>/edit/", views.exam_form_page_view, name="exam_edit"),
    path("manage/exams/groups/create/", views.exam_group_form_page_view, name="exam_group_create"),
    path("manage/exams/groups/<int:group_id>/edit/", views.exam_group_form_page_view, name="exam_group_edit"),
    path("manage/written-exams/", views.manage_written_exams_view, name="manage_written_exams"),
    path("manage/written-exams/create/", views.written_exam_form_page_view, name="written_exam_create"),
    path("manage/written-exams/<int:exam_id>/edit/", views.written_exam_form_page_view, name="written_exam_edit"),
    path("manage/exams/<int:exam_id>/builder/", views.exam_builder_view, name="exam_builder"),
    path("manage/exams/<int:exam_id>/import/", views.exam_import_questions_view, name="exam_import_questions"),
    path("manage/exams/<int:exam_id>/master-bank/", views.exam_master_bank_view, name="exam_master_bank"),
    path("manage/master-bank/", views.master_bank_hub_view, name="master_bank_hub"),
    path("manage/master-bank/filter/", views.exam_master_bank_filter_htmx, name="master_bank_filter_hub"),
    path("manage/exams/<int:exam_id>/master-bank/filter/", views.exam_master_bank_filter_htmx, name="exam_master_bank_filter"),
    path("manage/exams/<int:exam_id>/master-bank/import-selected/", views.exam_master_bank_import_selected_htmx, name="exam_master_bank_import_selected"),
    path("manage/exams/<int:exam_id>/master-bank/auto-generate/", views.exam_master_bank_auto_generate_htmx, name="exam_master_bank_auto_generate"),
    path("master-bank/bulk-import/", views.superadmin_master_mcq_import_view, name="superadmin_master_mcq_import"),
    path("manage/exams/<int:exam_id>/export/txt/", views.exam_export_txt_view, name="exam_export_txt"),
    path("manage/exams/<int:exam_id>/export/csv/", views.exam_export_csv_view, name="exam_export_csv"),
    path("manage/exams/<int:exam_id>/export/json/", views.exam_export_json_view, name="exam_export_json"),
    path("manage/exams/<int:exam_id>/print/", views.exam_print_paper_view, name="exam_print_paper"),
    path("manage/exams/<int:exam_id>/merit-list/", views.admin_exam_merit_list_view, name="admin_exam_merit_list"),
    path("manage/exams/<int:exam_id>/merit-list/print/", views.admin_exam_merit_list_print_view, name="admin_exam_merit_list_print"),
    path("manage/exams/<int:exam_id>/merit-list/csv/", views.admin_exam_merit_list_csv_view, name="admin_exam_merit_list_csv"),
    path("manage/books/", views.manage_books_view, name="manage_books"),
    path("manage/resources/", views.manage_resources_view, name="manage_resources"),
    path("manage/blog/", views.manage_blog_view, name="manage_blog"),
    
    # MCQ Exam Group / Model Test Series
    path("exams/groups/<str:group_slug>/", views.exam_group_detail_view, name="exam_group_detail"),
    path("exams/groups/<str:group_slug>/enroll/", views.exam_group_enroll_view, name="exam_group_enroll"),

    # MCQ Exam Student Test Engine
    path("exams/<str:exam_slug>/", views.exam_take_view, name="exam_take"),
    path("exams/<str:exam_slug>/take/", views.exam_take_view, name="exam_take_alias"),
    path("exams/<str:exam_slug>/submit/", views.exam_submit_view, name="exam_submit"),
    path("exams/<str:exam_slug>/result/<int:attempt_id>/", views.exam_result_view, name="exam_result"),
    path("exams/<str:exam_slug>/merit-list/", views.exam_merit_list_view, name="exam_merit_list"),

    # Public Course Syllabus, Checkout and Player
    path("<str:slug>/checkout/", views.course_checkout_view, name="checkout"),
    path("<str:slug>/", views.course_detail, name="detail"),
    path("<str:course_slug>/player/<str:lesson_slug>/", views.lesson_player_view, name="player"),
    path("lessons/<int:lesson_id>/complete-and-next/", views.complete_and_next_lesson, name="complete_and_next"),
    path("lessons/<int:lesson_id>/toggle-progress/", views.toggle_lesson_progress, name="toggle_progress"),
    
    # Public Books
    path("pub/books/", views.book_list, name="books_list"),
    path("pub/books/<str:slug>/", views.book_detail, name="book_detail"),
    
    # Public Free Resources
    path("pub/resources/", views.resource_list, name="resources_list"),
    path("pub/resources/<str:slug>/download/", views.resource_download, name="resource_download"),
    
    # Public Blog
    path("pub/blog/", views.blog_list, name="blog_list"),
    path("pub/blog/<str:slug>/", views.blog_detail, name="blog_detail"),
]
