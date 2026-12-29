from rest_framework import serializers

from apps.events.serializers import EventSerializer

from .models import Enrollment


class EnrollmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Enrollment
        fields = ("id", "event", "seeker", "status", "created_at", "updated_at")
        read_only_fields = fields


class EnrollmentDetailSerializer(EnrollmentSerializer):
    event = EventSerializer(read_only=True)
    event_state = serializers.ChoiceField(
        choices=["ongoing", "upcoming", "ended"], read_only=True
    )

    class Meta(EnrollmentSerializer.Meta):
        fields = EnrollmentSerializer.Meta.fields + ("event_state",)
