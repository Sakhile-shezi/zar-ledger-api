import os
from io import StringIO
from typing import Any
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

User = get_user_model()
PASSWORD = "correct-horse-battery"


class AuthTestCase(APITestCase):
    client: Any

    def setUp(self):
        cache.clear()  # Request limits are counted in the cache.
        self.addCleanup(cache.clear)

    def register(self, username="thandi", password=PASSWORD, **extra):
        data = {"username": username, "password": password, **extra}
        return self.client.post(reverse("register"), data, format="json")

    def login(self, password=PASSWORD):
        data = {"username": "thandi", "password": password}
        return self.client.post(reverse("token_obtain_pair"), data, format="json")


class RegisterTests(AuthTestCase):
    def test_new_user_can_register_and_log_in(self):
        response = self.register()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("password", response.data)
        self.assertEqual(self.login().status_code, 200)

    def test_cannot_register_as_admin(self):
        self.register(is_staff=True, is_superuser=True)
        user = User.objects.get()
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_username_must_be_unique_ignoring_case(self):
        self.register()
        self.assertIn("username", self.register(username="Thandi").data)
        self.assertEqual(User.objects.count(), 1)

    def test_weak_passwords_are_rejected(self):
        for password in ("12345678", "password", "short"):
            with self.subTest(password=password):
                response = self.register(password=password)
                self.assertEqual(response.status_code, 400)
                self.assertIn("password", response.data)

    def test_repeated_login_attempts_are_limited(self):
        statuses = [self.login("wrong").status_code for _ in range(11)]
        self.assertEqual(statuses, [401] * 10 + [429])


class CreateAdminTests(TestCase):
    def run_command(self, **env):
        with patch.dict(os.environ, env):
            call_command("create_admin", stdout=StringIO())

    def test_creates_admin_once_and_keeps_its_password(self):
        self.run_command(DJANGO_SUPERUSER_USERNAME="boss", DJANGO_SUPERUSER_PASSWORD="first-pass")
        self.run_command(DJANGO_SUPERUSER_USERNAME="boss", DJANGO_SUPERUSER_PASSWORD="other-pass")
        user = User.objects.get()
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password("first-pass"))

    def test_does_nothing_without_details(self):
        self.run_command(DJANGO_SUPERUSER_USERNAME="", DJANGO_SUPERUSER_PASSWORD="")
        self.assertFalse(User.objects.exists())
