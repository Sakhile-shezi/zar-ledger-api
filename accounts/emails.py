import logging

from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

logger = logging.getLogger(__name__)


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
