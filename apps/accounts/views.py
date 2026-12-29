from drf_spectacular.utils import extend_schema
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from . import serializers as inputs
from .permissions import IsVerifiedUser
from .services import tokens, verification


class CurrentAccount(GenericAPIView):
    serializer_class = inputs.CurrentProfile
    permission_classes = [IsVerifiedUser]

    def get(self, request):
        return Response(self.get_serializer(request.user.profile).data)


class PublicAction(GenericAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get_authenticate_header(self, request):
        return "Bearer"

    def validated(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data


class Signup(PublicAction):
    serializer_class = inputs.SignupInput

    @extend_schema(responses={201: inputs.Message})
    def post(self, request):
        verification.register(**self.validated(request))
        return Response({"detail": "Verification code sent."}, status=201)


class Verify(PublicAction):
    serializer_class = inputs.VerifyInput

    @extend_schema(responses=inputs.Message)
    def post(self, request):
        verification.verify(**self.validated(request))
        return Response({"detail": "Email verified."})


class Resend(PublicAction):
    serializer_class = inputs.EmailInput

    @extend_schema(responses=inputs.Message)
    def post(self, request):
        verification.resend(**self.validated(request))
        return Response({"detail": "Verification code sent."})


class Login(PublicAction):
    serializer_class = inputs.LoginInput

    @extend_schema(responses=inputs.TokenPair)
    def post(self, request):
        return Response(tokens.login(**self.validated(request)))


class Refresh(PublicAction):
    serializer_class = inputs.RefreshInput

    @extend_schema(responses=inputs.TokenPair)
    def post(self, request):
        return Response(tokens.consume(**self.validated(request)))


class Logout(GenericAPIView):
    serializer_class = inputs.RefreshInput
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={204: None})
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tokens.consume(**serializer.validated_data, owner=request.user)
        return Response(status=204)
