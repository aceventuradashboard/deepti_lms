"""Server-side role-based access control helpers."""
from functools import wraps

from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import PermissionDenied

from .models import UserRole


class RoleRequiredMixin(AccessMixin):
    """
    Class-based view mixin.

    - Anonymous users are redirected to the login page.
    - Authenticated users with the wrong role receive HTTP 403.
    """

    allowed_roles: tuple = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.is_active or request.user.role not in self.allowed_roles:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class AdminRequiredMixin(RoleRequiredMixin):
    allowed_roles = (UserRole.ADMIN,)


class TeacherRequiredMixin(RoleRequiredMixin):
    allowed_roles = (UserRole.TEACHER,)


class ParentRequiredMixin(RoleRequiredMixin):
    allowed_roles = (UserRole.PARENT,)


def role_required(*roles):
    """Decorator equivalent of RoleRequiredMixin for function-based views."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                from django.contrib.auth.views import redirect_to_login

                return redirect_to_login(request.get_full_path())
            if not request.user.is_active or request.user.role not in roles:
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
