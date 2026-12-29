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


class PageTests(AuthTestCase):
    def signup(self, **overrides):
        data = {"username": "thandi", "password1": PASSWORD, "password2": PASSWORD, **overrides}
        return self.client.post(reverse("signup"), data, follow=True)

    def test_signing_up_logs_you_in(self):
        response = self.signup()
        self.assertRedirects(response, reverse("transactions"))
        self.assertContains(response, "Welcome, thandi.")

    def test_signup_mistakes(self):
        User.objects.create_user("Sipho")
        cases = [
            {"password2": "other"},
            {"password1": "1", "password2": "1"},
            {"username": "sipho"},
        ]
        for data in cases:
            with self.subTest(**data):
                self.assertTrue(self.signup(**data).context["form"].errors)
        self.assertEqual(User.objects.count(), 1)

    def test_login_page(self):
        User.objects.create_user("thandi", password=PASSWORD)
        url = reverse("rest_framework:login")
        response = self.client.post(url, {"username": "thandi", "password": "wrong"})
        self.assertContains(response, "don't match")
        response = self.client.post(url, {"username": "thandi", "password": PASSWORD})
        self.assertRedirects(response, reverse("transactions"))

    def test_login_page_limits_attempts(self):
        url = reverse("rest_framework:login")
        data = {"username": "thandi", "password": "wrong"}
        statuses = [self.client.post(url, data).status_code for _ in range(11)]
        self.assertEqual(statuses, [200] * 10 + [429])

    def test_menu_is_on_every_page(self):
        open_pages = ["home", "signup", "rest_framework:login", "api-docs", "transaction-list"]
        for name in open_pages:
            with self.subTest(page=name):
                response = self.client.get(reverse(name), HTTP_ACCEPT="text/html")
                self.assertContains(response, "Log in</a>", status_code=response.status_code)
        self.assertContains(self.client.get("/nope/"), 'class="site-nav"', status_code=404)

        self.signup()
        for name in ["transactions", "summary", "api-docs", "transaction-list"]:
            with self.subTest(page=name):
                response = self.client.get(reverse(name), HTTP_ACCEPT="text/html")
                self.assertContains(response, "Log out</button>")

    def test_logged_in_users_skip_the_front_door(self):
        self.signup()
        for name in ("home", "signup", "rest_framework:login"):
            self.assertRedirects(self.client.get(reverse(name)), reverse("transactions"))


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
