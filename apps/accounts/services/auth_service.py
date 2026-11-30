"""Authentication-related business logic."""
from django.urls import reverse

from apps.accounts.models import UserRole

ROLE_HOME_URL_NAMES = {
    UserRole.ADMIN: "accounts:admin_dashboard",
    UserRole.TEACHER: "accounts:teacher_dashboard",
    UserRole.PARENT: "accounts:parent_dashboard",
}


def get_dashboard_url(user) -> str:
    """Return the dashboard URL that matches the user's role."""
    return reverse(ROLE_HOME_URL_NAMES[user.role])
