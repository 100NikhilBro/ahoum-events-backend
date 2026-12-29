from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Upper

from core.models import TimestampedModel


class Event(TimestampedModel):
    title = models.CharField(max_length=200)
    description = models.TextField()
    language = models.CharField(max_length=64, db_index=True)
    location = models.CharField(max_length=255, db_index=True)
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField()
    capacity = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)]
    )
    created_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="created_events"
    )

    class Meta:
        indexes = [
            models.Index(Upper("location"), name="event_location_upper"),
            models.Index(Upper("language"), name="event_language_upper"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ends_at__gt=models.F("starts_at")),
                name="event_positive_duration",
            ),
            models.CheckConstraint(
                condition=models.Q(capacity__isnull=True) | models.Q(capacity__gt=0),
                name="event_positive_capacity",
            ),
        ]
