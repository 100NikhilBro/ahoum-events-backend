from django.db import models


class Delivery(models.Model):
    class Kind(models.TextChoices):
        FOLLOW_UP = "follow_up"
        REMINDER = "reminder"

    enrollment = models.ForeignKey("enrollments.Enrollment", on_delete=models.CASCADE)
    kind = models.CharField(max_length=12, choices=Kind)
    # Creation time for follow-ups, event start for reminders.
    anchor = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    retry_at = models.DateTimeField(null=True)
    sent_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment", "kind", "anchor"],
                name="unique_scheduled_delivery",
            )
        ]
