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
        """Send each message separately, so nobody sees another person's address.

        When the same message goes to many people, one request carries them all.
        """
        batches = []
        for message in email_messages:
            payload = self._payload(message)
            to = payload.pop("to")
            if not batches or batches[-1][0] != payload:
                batches.append((payload, []))
            batches[-1][1].append(to)

        sent = 0
        for payload, recipients in batches:
            if len(recipients) == 1:
                self._post({**payload, "to": recipients[0]}, timeout=5.0)
            else:
                versions = [{"to": to} for to in recipients]
                self._post({**payload, "messageVersions": versions}, timeout=20.0)
            sent += len(recipients)
        return sent

    def _post(self, payload, timeout):
        response = httpx.post(
            API_URL, headers={"api-key": self.api_key}, json=payload, timeout=timeout
        )
        response.raise_for_status()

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
