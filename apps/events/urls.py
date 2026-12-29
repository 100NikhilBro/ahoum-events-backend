from django.urls import path

from .views import EventCollection, EventDetail, MyEvents

urlpatterns = [
    path("events/mine", MyEvents.as_view(), name="my-events"),
    path("events", EventCollection.as_view(), name="event-create"),
    path("events/<int:pk>", EventDetail.as_view(), name="event-detail"),
]
