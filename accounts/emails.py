import logging
from email.utils import parseaddr

import httpx
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives, mailers, send_mail
from django.template.loader import render_to_string
from django.urls import reverse

logger = logging.getLogger(__name__)

# Brevo's free plan sends 300 emails a day. This leaves room for welcome emails.
MAX_RECIPIENTS = 250


class NotSent(Exception):
    """Explains to an admin why an email wasn't sent."""


def send_welcome_email(user, request) -> None:
    """Welcome a new user. A failure is logged and never stops the sign-up.

    The username is left out on purpose: people choose it freely, so it could be
    used to put a web address in an email to somebody else.
    """
    context = {"app_url": request.build_absolute_uri(reverse("transactions"))}
    try:
        send_mail(
            subject="Welcome to ZAR Ledger",
            message=render_to_string("accounts/email/welcome.txt", context),
            html_message=render_to_string("accounts/email/welcome.html", context),
            from_email=None,  # DEFAULT_FROM_EMAIL
            recipient_list=[user.email],
        )
    except Exception:
        logger.exception("Could not send the welcome email to user %s", user.pk)


def people_with_email():
    return get_user_model().objects.filter(is_active=True).exclude(email="").order_by("username")


def test_address(user) -> str:
    """Where an admin's test email goes. An admin account may have no email address."""
    return user.email or parseaddr(settings.DEFAULT_FROM_EMAIL)[1]


def send_announcement(addresses, subject, message, request) -> int:
    """Send an admin's message to each address separately. Returns how many were sent."""
    if "dummy" in settings.MAILERS["default"]["BACKEND"]:
        raise NotSent("Email isn't set up. Add BREVO_API_KEY in Render.")

    # Ignore capital letters, so nobody gets the same message twice.
    addresses = list({address.lower(): address for address in addresses}.values())
    if len(addresses) > MAX_RECIPIENTS:
        raise NotSent(
            f"That is {len(addresses)} people. You can email up to {MAX_RECIPIENTS} at a time."
        )

    context = {
        "subject": subject,
        "message": message,
        "app_url": request.build_absolute_uri(reverse("transactions")),
    }
    text = render_to_string("accounts/email/announcement.txt", context)
    html = render_to_string("accounts/email/announcement.html", context)
    emails = []
    for address in addresses:
        email = EmailMultiAlternatives(subject, text, to=[address])
        email.attach_alternative(html, "text/html")
        emails.append(email)

    try:
        mailers["default"].send_messages(emails)
    except httpx.HTTPStatusError as exc:
        logger.exception("Brevo refused an admin's email")
        raise NotSent(f"Brevo answered {exc.response.status_code}: {_reason(exc)}") from exc
    except httpx.TimeoutException as exc:
        logger.exception("Brevo took too long to answer")
        raise NotSent(
            "Brevo took too long to answer. Check its logs before trying again, "
            "because the email may have been sent."
        ) from exc
    except httpx.HTTPError as exc:
        logger.exception("Could not reach Brevo")
        raise NotSent("Brevo can't be reached. Try again in a minute.") from exc
    return len(emails)


def _reason(exc: httpx.HTTPStatusError) -> str:
    try:
        return str(exc.response.json()["message"])
    except (ValueError, KeyError, TypeError):
        return "no reason given."
