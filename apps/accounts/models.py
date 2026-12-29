from django.contrib.auth.models import User
from django.db import models

from core.models import TimestampedModel


class UserProfile(TimestampedModel):
    class Role(models.TextChoices):
        SEEKER = "Seeker"
        FACILITATOR = "Facilitator"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    email = models.EmailField(unique=True)
    role = models.TextField(choices=Role)
    verified = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=["Seeker", "Facilitator"]),
                name="accounts_valid_role",
            )
        ]


class EmailOTP(TimestampedModel):
    profile = models.OneToOneField(UserProfile, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
