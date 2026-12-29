from django.urls import include, path, re_path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.notifications.views import DispatchNotifications
from core.exceptions import missing_route
from core.health import HealthView

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="docs", permanent=False)),
    path("internal/notifications/dispatch", DispatchNotifications.as_view()),
    path("auth/", include("apps.accounts.urls")),
    path("", include("apps.events.urls")),
    path("", include("apps.enrollments.urls")),
    path("health", HealthView.as_view()),
    path("schema", SpectacularAPIView.as_view(), name="schema"),
    path("docs", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    re_path(r"^.*$", missing_route, {"exception": None}),
]
