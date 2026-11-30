from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect
from django.views import View

from apps.accounts.forms import EmailAuthenticationForm
from apps.accounts.services.auth_service import get_dashboard_url


class RoleAwareLoginView(LoginView):
    """Email login. Authenticated users are sent to their role dashboard."""

    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        return get_dashboard_url(self.request.user)


class PostLogoutView(LogoutView):
    """Logout (POST only, CSRF protected)."""


class HomeRedirectView(View):
    """Send the visitor to the login page or to their role dashboard."""

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(get_dashboard_url(request.user))
        return redirect("accounts:login")
