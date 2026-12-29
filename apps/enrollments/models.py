from django.contrib.auth.models import User
from django.db import models

from core.models import TimestampedModel


class EnrollmentQuerySet(models.QuerySet):
    def active(self):
        return self.filter(status=Enrollment.Status.ENROLLED)


class Enrollment(TimestampedModel):
    class Status(models.TextChoices):
        ENROLLED = "enrolled"
        CANCELED = "canceled"

    event = models.ForeignKey(
        "events.Event", on_delete=models.CASCADE, related_name="enrollments"
    )
    seeker = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="enrollments"
    )
    status = models.TextField(choices=Status, default=Status.ENROLLED)
    objects = EnrollmentQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "seeker"],
                condition=models.Q(status="enrolled"),
                name="unique_active_enrollment",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["enrolled", "canceled"]),
                name="valid_enrollment_status",
            ),
        ]
