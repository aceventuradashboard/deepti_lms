
"""
Sidebar navigation configuration, one list per role.
"""

from .models import UserRole

NAVIGATION = {
    UserRole.ADMIN: [
        {
            "label": "Dashboard",
            "url_name": "accounts:admin_dashboard",
            "icon": "bi-speedometer2",
        },
        {
            "label": "Subject Master",
            "url_name": "subjects:subject_list",
            "icon": "bi-book",
        },
        {
            "label": "User Management",
            "url_name": "accounts:user_list",
            "icon": "bi-people",
        },
        {
            "label": "Teacher Management",
            "url_name": "teachers:teacher_list",
            "icon": "bi-person-video3",
        },
        {
            "label": "Student Management",
            "url_name": "students:student_list",
            "icon": "bi-mortarboard",
        },
        {
            "label": "Fee Management",
            "url_name": "billing:cycle_list",
            "icon": "bi-wallet2",
        },
        {
            "label": "Report Management",
            "url_name": "accounts:report_management",
            "icon": "bi-bar-chart-line",
        },
    ],

    UserRole.TEACHER: [
        {
            "label": "Overview",
            "url_name": "accounts:teacher_dashboard",
            "icon": "bi-grid-1x2",
        },
        {
            "label": "My Timetable",
            "url_name": "accounts:teacher_timetable",
            "icon": "bi-calendar3",
        },
        {
            "label": "My Students",
            "url_name": "accounts:teacher_students",
            "icon": "bi-people",
        },
    ],

    UserRole.PARENT: [
        {
            "label": "Dashboard",
            "url_name": "accounts:parent_dashboard",
            "icon": "bi-speedometer2",
        },
        {
            "label": "My Enrolled Courses",
            "url_name": "accounts:parent_courses",
            "icon": "bi-journal-bookmark",
        },
        {
            "label": "Fee",
            "url_name": "billing:parent_fees",
            "icon": "bi-wallet2",
        },
    ],
}
