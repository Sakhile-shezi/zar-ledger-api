import os
from io import StringIO
from typing import Any
from unittest.mock import patch

import httpx
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.brevo import EmailBackend

User = get_user_model()
PASSWORD = "correct-horse-battery"


class AuthTestCase(APITestCase):
    client: Any

    def setUp(self):
        cache.clear()  # Request limits are counted in the cache.
        self.addCleanup(cache.clear)

    def register(self, username="thandi", password=PASSWORD, **extra):
        data = {
            "username": username,
            "email": f"{username}@example.com",
            "password": password,
            **extra,
        }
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
        data = {
            "username": "thandi",
            "email": "thandi@example.com",
            "password1": PASSWORD,
            "password2": PASSWORD,
            **overrides,
        }
        return self.client.post(reverse("signup"), data, follow=True)

    def test_signing_up_logs_you_in(self):
        response = self.signup()
        self.assertRedirects(response, reverse("transactions"))
        self.assertContains(response, "Welcome, thandi.")

    def test_signup_mistakes(self):
        User.objects.create_user("Sipho", "sipho@example.com")
        cases = [
            {"email": ""},
            {"email": "thandi"},
            {"email": "SIPHO@example.com"},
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


class WelcomeEmailTests(AuthTestCase):
    def test_sent_after_signing_up_on_the_website_or_api(self):
        form = {"username": "thandi", "email": "thandi@example.com"}
        self.client.post(reverse("signup"), {**form, "password1": PASSWORD, "password2": PASSWORD})
        self.register("sipho")

        self.assertEqual(
            [message.to for message in mail.outbox], [["thandi@example.com"], ["sipho@example.com"]]
        )
        self.assertIn("http://testserver/transactions/", mail.outbox[0].body)

    def test_not_sent_when_signing_up_fails(self):
        self.register(password="short")
        self.assertEqual(mail.outbox, [])

    def test_signing_up_works_when_the_email_fails(self):
        error = httpx.ConnectError("down")
        with (
            patch("accounts.emails.send_mail", side_effect=error),
            self.assertLogs("accounts.emails", "ERROR"),
        ):
            self.assertEqual(self.register().status_code, 201)
        self.assertEqual(self.login().status_code, 200)


class ProfileTests(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user("thandi", "thandi@example.com", PASSWORD)
        self.client.force_login(self.user)

    def test_needs_a_login(self):
        self.client.logout()
        login_url = reverse("rest_framework:login")
        for name in ("profile", "change-password"):
            response = self.client.get(reverse(name))
            self.assertRedirects(response, f"{login_url}?next={reverse(name)}")

    def test_changing_details(self):
        data = {"first_name": "Thandi", "last_name": "M", "email": "new@example.com"}
        response = self.client.post(
            reverse("profile"), {**data, "username": "boss", "is_superuser": "1"}, follow=True
        )
        self.assertContains(response, "Your details are saved.")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "new@example.com")
        self.assertEqual(self.user.get_full_name(), "Thandi M")
        self.assertEqual(self.user.username, "thandi")
        self.assertFalse(self.user.is_superuser)

    def test_email_must_be_your_own(self):
        User.objects.create_user("sipho", "sipho@example.com")
        response = self.client.post(reverse("profile"), {"email": "SIPHO@example.com"})
        self.assertContains(response, "Another account already uses that email address.")
        response = self.client.post(reverse("profile"), {"email": "thandi@example.com"})
        self.assertRedirects(response, reverse("profile"))

    def test_changing_the_password(self):
        new = "another-good-passphrase"
        data = {"old_password": "wrong", "new_password1": new, "new_password2": new}
        response = self.client.post(reverse("change-password"), data)
        self.assertTrue(response.context["form"].errors)

        response = self.client.post(reverse("change-password"), {**data, "old_password": PASSWORD})
        self.assertRedirects(response, reverse("profile"))  # Still logged in.
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new))


class EmailUsersTests(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser("boss", "boss@example.com", PASSWORD)
        self.thandi = User.objects.create_user("thandi", "thandi@example.com")
        self.sipho = User.objects.create_user("sipho", "sipho@example.com")
        self.no_email = User.objects.create_user("noemail")
        User.objects.create_user("gone", "gone@example.com", is_active=False)
        self.client.force_login(self.admin)

    def send(self, name="email-users", **extra):
        data = {"audience": "everyone", "subject": "News", "message": "Hello <b>all</b>", **extra}
        return self.client.post(reverse(name), data, follow=True)

    def recipients(self):
        return sorted(address for message in mail.outbox for address in message.to)

    def test_only_admins_can_use_it(self):
        for user in (self.thandi, User.objects.create_user("staff", is_staff=True)):
            self.client.force_login(user)
            for name in ("email-users", "email-users-test"):
                self.assertEqual(self.send(name).status_code, 404)
        self.assertEqual(mail.outbox, [])

    def test_everyone_gets_their_own_email(self):
        self.assertContains(self.send(), "to 3 people.")
        self.assertEqual(
            self.recipients(), ["boss@example.com", "sipho@example.com", "thandi@example.com"]
        )
        self.assertTrue(all(len(message.to) == 1 for message in mail.outbox))
        self.assertIn("Hello <b>all</b>", mail.outbox[0].body)
        self.assertIn("Hello &lt;b&gt;all&lt;/b&gt;", mail.outbox[0].alternatives[0].content)

    def test_selected_people(self):
        response = self.send(audience="selected", people=[self.sipho.pk])
        self.assertContains(response, "to 1 person.")
        self.assertEqual(self.recipients(), ["sipho@example.com"])

    def test_nobody_selected(self):
        self.assertContains(self.send(audience="selected"), "Tick at least one person.")
        self.send(audience="selected", people=[self.no_email.pk])
        self.assertEqual(mail.outbox, [])

    def test_a_test_only_goes_to_the_admin(self):
        self.assertContains(self.send("email-users-test"), "Test sent to boss@example.com")
        self.assertEqual(self.recipients(), ["boss@example.com"])

    @override_settings(DEFAULT_FROM_EMAIL="ZAR Ledger <sender@example.com>")
    def test_an_admin_without_an_email_gets_the_test_at_the_sender_address(self):
        User.objects.filter(pk=self.admin.pk).update(email="")
        self.send("email-users-test")
        self.assertEqual(self.recipients(), ["sender@example.com"])

    def test_too_many_people(self):
        with patch("accounts.emails.MAX_RECIPIENTS", 2):
            self.assertContains(self.send(), "That is 3 people.")
        self.assertEqual(mail.outbox, [])

    def test_a_refusal_is_explained_and_the_message_is_kept(self):
        request = httpx.Request("POST", "https://test")
        reply = httpx.Response(401, json={"message": "Unrecognised IP"}, request=request)
        with (
            patch("accounts.brevo.httpx.post", return_value=reply),
            override_settings(
                MAILERS={
                    "default": {
                        "BACKEND": "accounts.brevo.EmailBackend",
                        "OPTIONS": {"api_key": "secret"},
                    }
                }
            ),
            self.assertLogs("accounts.emails", "ERROR"),
        ):
            response = self.send()
        self.assertContains(response, "Brevo answered 401: Unrecognised IP")
        self.assertContains(response, "Hello &lt;b&gt;all&lt;/b&gt;")

    @override_settings(
        MAILERS={"default": {"BACKEND": "django.core.mail.backends.dummy.EmailBackend"}}
    )
    def test_says_when_email_is_not_set_up(self):
        self.assertContains(self.send(), "Email isn&#x27;t set up.")


class BrevoTests(SimpleTestCase):
    def send(self, status):
        message = mail.EmailMultiAlternatives(
            "Hello", "Text", "ZAR Ledger <me@example.com>", ["you@example.com"]
        )
        message.attach_alternative("<p>HTML</p>", "text/html")
        reply = httpx.Response(status, request=httpx.Request("POST", "https://test"))
        with patch("accounts.brevo.httpx.post", return_value=reply) as post:
            sent = EmailBackend(alias="default", api_key="secret").send_messages([message])
        return sent, post.call_args.kwargs

    def test_sends_what_brevo_expects(self):
        sent, request = self.send(201)
        self.assertEqual(sent, 1)
        self.assertEqual(request["headers"], {"api-key": "secret"})
        self.assertEqual(
            request["json"],
            {
                "sender": {"name": "ZAR Ledger", "email": "me@example.com"},
                "to": [{"email": "you@example.com"}],
                "subject": "Hello",
                "textContent": "Text",
                "htmlContent": "<p>HTML</p>",
            },
        )

    def test_the_same_message_to_many_people_is_one_request(self):
        messages = [
            mail.EmailMessage("Hello", "Text", "me@example.com", [f"{name}@example.com"])
            for name in ("a", "b")
        ]
        reply = httpx.Response(201, request=httpx.Request("POST", "https://test"))
        with patch("accounts.brevo.httpx.post", return_value=reply) as post:
            sent = EmailBackend(alias="default", api_key="secret").send_messages(messages)
        self.assertEqual(sent, 2)
        post.assert_called_once()
        payload = post.call_args.kwargs["json"]
        self.assertNotIn("to", payload)
        self.assertEqual(
            payload["messageVersions"],
            [{"to": [{"email": "a@example.com"}]}, {"to": [{"email": "b@example.com"}]}],
        )

    def test_a_refusal_is_an_error(self):
        with self.assertRaises(httpx.HTTPStatusError):
            self.send(401)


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
