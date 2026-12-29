import json
from http.client import HTTPException, HTTPSConnection

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class BrevoBackend(BaseEmailBackend):
    """Send this project's plain text transactional messages over HTTPS."""

    def send_messages(self, email_messages):
        count = 0
        for message in email_messages:
            if not message.to:
                continue
            connection = HTTPSConnection(
                "api.brevo.com", timeout=settings.EMAIL_TIMEOUT
            )
            try:
                payload = {
                    "sender": {
                        "name": settings.DEFAULT_FROM_NAME,
                        "email": settings.DEFAULT_FROM_EMAIL,
                    },
                    "to": [{"email": address} for address in message.to],
                    "subject": message.subject,
                    "textContent": message.body,
                }
                connection.request(
                    "POST",
                    "/v3/smtp/email",
                    body=json.dumps(payload).encode(),
                    headers={
                        "api-key": settings.BREVO_API_KEY,
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                )
                response = connection.getresponse()
                if response.status != 201:
                    raise OSError(f"Brevo rejected delivery ({response.status})")
                count += 1
            except (HTTPException, OSError):
                if not self.fail_silently:
                    raise OSError("Transactional email failed") from None
            finally:
                connection.close()
        return count
