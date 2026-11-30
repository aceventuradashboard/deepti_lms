from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.models import User, UserRole


class UserModelTests(TestCase):
    def test_exactly_three_roles_exist(self):
        self.assertEqual(set(UserRole.values), {"ADMIN", "TEACHER", "PARENT"})

    def test_create_user_defaults_to_parent_and_hashes_password(self):
        user = User.objects.create_user(
            email="Parent@Example.com", password="S3cure-pass!", first_name="Pat"
        )
        self.assertEqual(user.role, UserRole.PARENT)
        self.assertEqual(user.email, "parent@example.com")
        self.assertNotEqual(user.password, "S3cure-pass!")
        self.assertTrue(user.check_password("S3cure-pass!"))

    def test_create_superuser_is_admin_role(self):
        user = User.objects.create_superuser(
            email="root@example.com", password="S3cure-pass!", first_name="Root"
        )
        self.assertEqual(user.role, UserRole.ADMIN)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_email_is_required(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(email="", password="x", first_name="A")

    def test_email_is_unique(self):
        User.objects.create_user(email="a@example.com", password="x", first_name="A")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(email="A@example.com", password="x", first_name="B")

    def test_invalid_role_rejected_by_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                email="bad@example.com", password="x", first_name="Bad", role="STUDENT"
            )

    def test_full_name(self):
        user = User(email="n@example.com", first_name="Ada", last_name="Lovelace")
        self.assertEqual(user.get_full_name(), "Ada Lovelace")
