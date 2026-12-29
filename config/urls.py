from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny
from rest_framework_simplejwt.views import TokenRefreshView

from accounts.views import (
    ChangePasswordPage,
    HomePage,
    LoginPage,
    LoginView,
    RegisterView,
    SignupPage,
    email_users,
    profile,
)

auth_pages = [
    path("login/", LoginPage.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
]

urlpatterns = [
    path("", HomePage.as_view(), name="home"),
    path("signup/", SignupPage.as_view(), name="signup"),
    path("profile/", profile, name="profile"),
    path("profile/password/", ChangePasswordPage.as_view(), name="change-password"),
    path("email-users/", email_users, name="email-users"),
    path("email-users/test/", email_users, {"is_test": True}, name="email-users-test"),
    path("admin/", admin.site.urls),
    # REST Framework's own pages look for login and logout under this namespace.
    path("", include((auth_pages, "rest_framework"))),
    path("", include("ledger.page_urls")),
    path("api/auth/register/", RegisterView.as_view(), name="register"),
    path("api/auth/token/", LoginView.as_view(), name="token_obtain_pair"),
    path("api/auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path(
        "api/schema/",
        SpectacularAPIView.as_view(permission_classes=[AllowAny]),
        name="api-schema",
    ),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(
            url_name="api-schema",
            template_name="api_docs.html",
            permission_classes=[AllowAny],
        ),
        name="api-docs",
    ),
    path("api/", include("ledger.urls")),
]
