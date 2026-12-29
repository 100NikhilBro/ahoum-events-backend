from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import UserProfile


class EmailInput(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return value.lower()


class LoginInput(EmailInput):
    password = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=128
    )


class SignupInput(LoginInput):
    role = serializers.ChoiceField(choices=UserProfile.Role.choices)

    def validate(self, attrs):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError(
                "Only email, password and role are accepted."
            )
        validate_password(attrs["password"], User(email=attrs["email"]))
        return attrs


class VerifyInput(EmailInput):
    otp = serializers.RegexField(
        r"\A[0-9]{6}\Z", trim_whitespace=False, write_only=True
    )


class RefreshInput(serializers.Serializer):
    refresh = serializers.CharField(write_only=True, max_length=4096)


class TokenPair(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


class Message(serializers.Serializer):
    detail = serializers.CharField()


class CurrentProfile(serializers.ModelSerializer):
    class Meta:
        model = UserProfile
        fields = ("email", "role")
        read_only_fields = fields
