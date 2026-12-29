import json
from urllib.request import urlopen
from uuid import uuid4

from django.core.mail import send_mail


def test_smtp_delivery(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    subject = f"smoke-{uuid4().hex}"
    assert (
        send_mail(subject, "Local SMTP check", "app@example.test", ["qa@example.test"])
        == 1
    )
    with urlopen(
        f"http://mailpit:8025/api/v1/search?query={subject}", timeout=5
    ) as result:
        messages = json.load(result)["messages"]
    assert [item["Subject"] for item in messages] == [subject]
