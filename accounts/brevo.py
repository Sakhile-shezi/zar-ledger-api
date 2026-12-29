"""Send Django emails through Brevo's web API.

Render's free plan blocks the ports that ordinary email (SMTP) uses.
"""

from email.utils import parseaddr

import httpx
from django.core.mail.backends.base import BaseEmailBackend

API_URL = "https://api.brevo.com/v3/smtp/email"


class EmailBackend(BaseEmailBackend):
    def __init__(self, *args, api_key: str, **kwargs):
        super().__init__(*args, **kwargs)
        self.api_key = api_key

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            response = httpx.post(
                API_URL,
                headers={"api-key": self.api_key},
                json=self._payload(message),
                timeout=5.0,
            )
            response.raise_for_status()
            sent += 1
        return sent

    @staticmethod
    def _payload(message) -> dict:
        name, address = parseaddr(message.from_email)
        payload = {
            "sender": {"name": name or address, "email": address},
            "to": [{"email": recipient} for recipient in message.to],
            "subject": message.subject,
            "textContent": message.body,
        }
        for content, mimetype in getattr(message, "alternatives", []):
            if mimetype == "text/html":
                payload["htmlContent"] = content
        return payload
