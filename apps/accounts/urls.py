from django.urls import path

from . import views

urlpatterns = [
    path("me", views.CurrentAccount.as_view()),
    path("signup", views.Signup.as_view()),
    path("verify-email", views.Verify.as_view()),
    path("resend-otp", views.Resend.as_view()),
    path("login", views.Login.as_view()),
    path("refresh", views.Refresh.as_view()),
    path("logout", views.Logout.as_view()),
]
