from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User, UserRole

PASSWORD = "S3cure-pass!"


def make_user(role, email=None):
    return User.objects.create_user(
        email=email or f"{role.lower()}@example.com",
        password=PASSWORD,
        first_name=role.title(),
        role=role,
    )


class LoginTests(TestCase):
    def test_login_page_renders(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sign in")

    def test_login_redirects_each_role_to_its_dashboard(self):
        expected = {
            UserRole.ADMIN: "accounts:admin_dashboard",
            UserRole.TEACHER: "accounts:teacher_dashboard",
            UserRole.PARENT: "accounts:parent_dashboard",
        }
        for role, url_name in expected.items():
            with self.subTest(role=role):
                user = make_user(role)
                response = self.client.post(
                    reverse("accounts:login"),
                    {"username": user.email, "password": PASSWORD},
                )
                self.assertRedirects(response, reverse(url_name))
                self.client.logout()

    def test_invalid_login_shows_error(self):
        make_user(UserRole.PARENT)
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "parent@example.com", "password": "wrong"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct email address and password.")

    def test_home_redirects_anonymous_to_login(self):
        response = self.client.get(reverse("accounts:home"))
        self.assertRedirects(response, reverse("accounts:login"))

    def test_logout_requires_post(self):
        user = make_user(UserRole.PARENT)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))


class RoleAccessTests(TestCase):
    dashboards = {
        UserRole.ADMIN: "accounts:admin_dashboard",
        UserRole.TEACHER: "accounts:teacher_dashboard",
        UserRole.PARENT: "accounts:parent_dashboard",
    }

    def test_anonymous_is_redirected_to_login(self):
        for url_name in self.dashboards.values():
            with self.subTest(url=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response.url)

    def test_each_role_can_only_open_its_own_dashboard(self):
        for role, own_url in self.dashboards.items():
            user = make_user(role, email=f"{role.lower()}-rbac@example.com")
            self.client.force_login(user)
            for other_role, url_name in self.dashboards.items():
                with self.subTest(role=role, target=other_role):
                    expected = 200 if other_role == role else 403
                    self.assertEqual(self.client.get(reverse(url_name)).status_code, expected)
            self.client.logout()

    def test_inactive_user_is_denied(self):
        user = make_user(UserRole.ADMIN, email="inactive@example.com")
        self.client.force_login(user)
        user.is_active = False
        user.save()
        response = self.client.get(reverse("accounts:admin_dashboard"))
        self.assertIn(response.status_code, (302, 403))
