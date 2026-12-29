from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework.exceptions import ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsSeeker

from . import services
from .models import Enrollment
from .selectors import seeker_enrollments
from .serializers import EnrollmentDetailSerializer, EnrollmentSerializer


class SeekerEnrollments(ListAPIView):
    """List your non-canceled enrollments with event details."""

    serializer_class = EnrollmentDetailSerializer
    permission_classes = [IsSeeker]
    queryset = Enrollment.objects.none()
    past = False

    def get_queryset(self):
        return seeker_enrollments(seeker=self.request.user, past=self.past)


@extend_schema_view(
    post=extend_schema(
        request=None,
        responses={201: EnrollmentSerializer},
        summary="Enroll in an event",
    )
)
class Enroll(APIView):
    permission_classes = [IsSeeker]
    operation = staticmethod(services.enroll)
    success_status = 201

    def post(self, request, pk):
        if request.data != {}:
            raise ValidationError("Send no enrollment fields.", code="validation_error")
        booking = self.operation(event_id=pk, seeker=request.user)
        return Response(EnrollmentSerializer(booking).data, status=self.success_status)


@extend_schema_view(
    post=extend_schema(
        request=None,
        responses={200: EnrollmentSerializer},
        summary="Cancel your enrollment",
    )
)
class CancelEnrollment(Enroll):
    operation = staticmethod(services.cancel)
    success_status = 200
