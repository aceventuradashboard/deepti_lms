
from django.urls import path

from apps.accounts.views.auth_views import (
    HomeRedirectView,
    PostLogoutView,
    RoleAwareLoginView,
)

from apps.accounts.views.admin_views import (
    AdminDashboardView,
    UserCreateView,
    UserListView,
    UserToggleActiveView,
    UserUpdateView,
    UserPasswordUpdateView,
)

from apps.accounts.views.admin_report_views import (
    AdminTeacherReportView,
    AdminReportManagementView,
    AdminFeeReportView,
    AdminStudentReportView,
)

from apps.accounts.views.admin_directory_views import (
    AdminStudentDirectoryView,
    AdminTeacherDirectoryView,
    AdminSubjectDirectoryView,
)

from apps.accounts.views.teacher_views import (
    TeacherDashboardView,
    TeacherTimetableView,
    TeacherStudentsView,
    TeacherStudentProfileView,
)

from apps.accounts.views.cancellation_views import (
    TeacherCancelSessionView,
    AdminRestoreSessionView,
)

from apps.accounts.views.parent_views import (
    ParentDashboardView,
    ParentCoursesView,
    ParentCourseDetailView,
)


app_name = "accounts"

urlpatterns = [

    # --------------------------------------------------
    # AUTHENTICATION
    # --------------------------------------------------

    path("", HomeRedirectView.as_view(), name="home"),
    path("login/", RoleAwareLoginView.as_view(), name="login"),
    path("logout/", PostLogoutView.as_view(), name="logout"),


    # --------------------------------------------------
    # ADMIN DASHBOARD
    # --------------------------------------------------

    path(
        "admin-portal/",
        AdminDashboardView.as_view(),
        name="admin_dashboard",
    ),


    # --------------------------------------------------
    # ADMIN DASHBOARD DIRECTORIES
    # --------------------------------------------------

    path(
        "admin-portal/directory/students/",
        AdminStudentDirectoryView.as_view(),
        name="admin_student_directory",
    ),

    path(
        "admin-portal/directory/teachers/",
        AdminTeacherDirectoryView.as_view(),
        name="admin_teacher_directory",
    ),

    path(
        "admin-portal/directory/subjects/",
        AdminSubjectDirectoryView.as_view(),
        name="admin_subject_directory",
    ),


    # --------------------------------------------------
    # ADMIN USER MANAGEMENT
    # --------------------------------------------------

    path(
        "admin-portal/users/",
        UserListView.as_view(),
        name="user_list",
    ),

    path(
        "admin-portal/users/add/",
        UserCreateView.as_view(),
        name="user_create",
    ),

    path(
        "admin-portal/users/<int:pk>/edit/",
        UserUpdateView.as_view(),
        name="user_update",
    ),

    path(
        "admin-portal/users/<int:pk>/toggle-active/",
        UserToggleActiveView.as_view(),
        name="user_toggle_active",
    ),

    path(
        "admin-portal/users/<int:pk>/password/",
        UserPasswordUpdateView.as_view(),
        name="user_password_update",
    ),


    # --------------------------------------------------
    # TEACHER PORTAL
    # --------------------------------------------------

    path(
        "teacher-portal/",
        TeacherDashboardView.as_view(),
        name="teacher_dashboard",
    ),

    path(
        "teacher-portal/timetable/",
        TeacherTimetableView.as_view(),
        name="teacher_timetable",
    ),

    path(
        "teacher-portal/students/",
        TeacherStudentsView.as_view(),
        name="teacher_students",
    ),

    path(
        "teacher-portal/students/<int:pk>/",
        TeacherStudentProfileView.as_view(),
        name="teacher_student_detail",
    ),


    # --------------------------------------------------
    # PARENT PORTAL
    # --------------------------------------------------

    path("parent-portal/privacy-consent/<int:student_id>/", __import__("apps.accounts.views.parent_views", fromlist=["parent_consent_view"]).parent_consent_view, name="parent_consent"),
    path(
        "parent-portal/",
        ParentDashboardView.as_view(),
        name="parent_dashboard",
    ),

    path(
        "parent-portal/courses/",
        ParentCoursesView.as_view(),
        name="parent_courses",
    ),

    path(
        "parent-portal/courses/<int:mapping_pk>/",
        ParentCourseDetailView.as_view(),
        name="parent_course_detail",
    ),

    # --------------------------------------------------
    # ADMIN REPORT MANAGEMENT
    # --------------------------------------------------

    path("admin-portal/reports/", AdminReportManagementView.as_view(), name="report_management"),
    path("admin-portal/reports/fees/", AdminFeeReportView.as_view(), name="admin_fee_report"),
    path("admin-portal/reports/students/", AdminStudentReportView.as_view(), name="admin_student_report"),
    path("admin-portal/reports/teachers/", AdminTeacherReportView.as_view(), name="admin_teacher_report"),

        # --------------------------------------------------
    # SESSION CANCELLATION AND RESTORATION
    # --------------------------------------------------

    path(
        "teacher-portal/sessions/<int:session_id>/cancel/",
        TeacherCancelSessionView.as_view(),
        name="teacher_cancel_session",
    ),

    path(
        "admin-portal/sessions/<int:session_id>/restore/",
        AdminRestoreSessionView.as_view(),
        name="admin_restore_session",
    ),

]
