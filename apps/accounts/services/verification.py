import secrets
from smtplib import SMTPException
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import APIException, Throttled, ValidationError

from ..models import EmailOTP, UserProfile


class DeliveryError(APIException):
    status_code = 503
    default_detail = "Unable to send verification email."
    default_code = "delivery_failed"


def digest(profile, code):
    return salted_hmac(
        "email-verification", f"{profile.pk}:{code}", algorithm="sha256"
    ).hexdigest()


def issue(profile, previous_digest=None):
    code = f"{secrets.randbelow(1000000):06d}"
    while previous_digest == digest(profile, code):
        code = f"{secrets.randbelow(1000000):06d}"
    EmailOTP.objects.update_or_create(
        profile=profile,
        defaults={
            "digest": digest(profile, code),
            "expires_at": timezone.now() + settings.OTP_TTL,
            "attempts": 0,
        },
    )
    try:
        sent = send_mail(
            "Verify your email",
            f"Your verification code is {code}. It expires in five minutes.",
            None,
            [profile.email],
        )
    except (OSError, SMTPException) as exc:
        raise DeliveryError() from exc
    if not sent:
        raise DeliveryError()


def register(email, password, role):
    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=uuid4().hex, email=email, password=password, is_active=False
            )
            profile = UserProfile.objects.create(user=user, email=email, role=role)
            issue(profile)
    except IntegrityError as exc:
        if UserProfile.objects.filter(email=email).exists():
            raise ValidationError(
                "Email already registered.", code="duplicate_email"
            ) from exc
        raise


def pending(email):
    profile = (
        UserProfile.objects.select_for_update()
        .filter(email=email, verified=False)
        .first()
    )
    if not profile:
        raise ValidationError(
            "No pending verification.", code="verification_unavailable"
        )
    return profile


@transaction.atomic
def resend(email):
    profile = pending(email)
    remaining = (
        profile.emailotp.expires_at
        - settings.OTP_TTL
        + settings.OTP_COOLDOWN
        - timezone.now()
    ).total_seconds()
    if remaining > 0:
        raise Throttled(wait=remaining)
    issue(profile, previous_digest=profile.emailotp.digest)


def verify(email, otp):
    with transaction.atomic():
        profile = pending(email)
        record = profile.emailotp
        if timezone.now() >= record.expires_at:
            raise ValidationError("Code expired.", code="otp_expired")
        if record.attempts >= settings.OTP_MAX_ATTEMPTS:
            raise ValidationError("Request a new code.", code="otp_locked")
        if secrets.compare_digest(record.digest, digest(profile, otp)):
            profile.verified = True
            profile.save(update_fields=["verified", "updated_at"])
            User.objects.filter(pk=profile.user_id).update(is_active=True)
            record.delete()
            return
        record.attempts += 1
        record.save(update_fields=["attempts", "updated_at"])
    # Commit failed attempts before raising the API error.
    raise ValidationError("Incorrect code.", code="invalid_otp")
