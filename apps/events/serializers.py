from django.utils import timezone
from rest_framework import serializers

from .models import Event


class EventSerializer(serializers.ModelSerializer):
    capacity = serializers.IntegerField(
        min_value=1, max_value=2147483647, allow_null=True, default=None
    )

    class Meta:
        model = Event
        fields = (
            "id",
            "title",
            "description",
            "language",
            "location",
            "starts_at",
            "ends_at",
            "capacity",
            "created_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_by", "created_at", "updated_at")

    def validate(self, attrs):
        writable = set(self.fields) - set(self.Meta.read_only_fields)
        if set(self.initial_data) - writable:
            raise serializers.ValidationError("Unexpected or read-only field.")
        if not attrs:
            raise serializers.ValidationError("Provide at least one field.")
        start = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        end = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if end <= start:
            raise serializers.ValidationError({"ends_at": "End must be after start."})
        if (
            self.instance is None or start != self.instance.starts_at
        ) and start <= timezone.now():
            raise serializers.ValidationError(
                {"starts_at": "New start times must be in the future."}
            )
        return attrs

    def update(self, instance, validated_data):
        # EventDetail holds the same row lock used by enrollment writes.
        capacity = validated_data.get("capacity")
        if capacity is not None and capacity < instance.enrollments.active().count():
            raise serializers.ValidationError(
                "Capacity cannot be below active enrollments.",
                code="capacity_below_enrollments",
            )
        return super().update(instance, validated_data)


class OwnedEventSerializer(EventSerializer):
    total_enrollments = serializers.IntegerField(read_only=True)
    available_seats = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta(EventSerializer.Meta):
        fields = EventSerializer.Meta.fields + ("total_enrollments", "available_seats")
