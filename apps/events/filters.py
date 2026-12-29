from rest_framework import serializers


class EventQuery(serializers.Serializer):
    location = serializers.CharField(max_length=255, required=False)
    language = serializers.CharField(max_length=64, required=False)
    q = serializers.CharField(
        max_length=200,
        required=False,
        help_text="Literal substring in title or description.",
    )
    starts_after = serializers.DateTimeField(
        required=False, help_text="Exclusive lower bound on start time."
    )
    starts_before = serializers.DateTimeField(
        required=False, help_text="Exclusive upper bound on start time."
    )
    ordering = serializers.ChoiceField(
        choices=["upcoming", "starts_at", "-starts_at"], default="upcoming"
    )

    def validate(self, attrs):
        for key in self.initial_data:
            if key not in self.fields and key not in {"page", "page_size", "format"}:
                raise serializers.ValidationError("Unknown query parameter.")
            if len(self.initial_data.getlist(key)) != 1:
                raise serializers.ValidationError(
                    "Provide each query parameter only once."
                )
            if key in self.fields and not self.initial_data[key].strip():
                raise serializers.ValidationError({key: "Value cannot be blank."})
        lower, upper = attrs.get("starts_after"), attrs.get("starts_before")
        if lower and upper and lower >= upper:
            raise serializers.ValidationError(
                {"starts_before": "Must be later than starts_after."}
            )
        return attrs
