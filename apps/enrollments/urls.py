from django.urls import path

from .views import CancelEnrollment, Enroll, SeekerEnrollments

urlpatterns = [
    path(
        "enrollments/past",
        SeekerEnrollments.as_view(past=True),
        name="past-enrollments",
    ),
    path(
        "enrollments/upcoming", SeekerEnrollments.as_view(), name="upcoming-enrollments"
    ),
    path("events/<int:pk>/enroll", Enroll.as_view(), name="enroll"),
    path(
        "events/<int:pk>/cancel-enrollment",
        CancelEnrollment.as_view(),
        name="cancel-enrollment",
    ),
]
