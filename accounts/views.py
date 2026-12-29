from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import FormView, TemplateView
from rest_framework import generics, permissions
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView

from .emails import send_welcome_email
from .forms import SignupForm
from .serializers import RegisterSerializer


class HomePage(TemplateView):
    template_name = "accounts/home.html"

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("transactions")
        return super().get(request, *args, **kwargs)


class SignupPage(FormView):
    template_name = "accounts/signup.html"
    form_class = SignupForm
    success_url = reverse_lazy("transactions")
    throttle_scope = "register"

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("transactions")
        return super().get(request, *args, **kwargs)

    def form_valid(self, form):
        if not ScopedRateThrottle().allow_request(self.request, self):
            form.add_error(None, "Too many new accounts from this connection. Try again later.")
            return self.form_invalid(form)
        user = form.save()
        login(self.request, user)
        send_welcome_email(user, self.request)
        messages.success(
            self.request, f"Welcome, {user.get_username()}. Add the first thing you spent money on."
        )
        return super().form_valid(form)


class LoginPage(auth_views.LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True
    throttle_scope = "login"

    def post(self, request, *args, **kwargs):
        if not ScopedRateThrottle().allow_request(request, self):
            context = self.get_context_data(form=self.form_class(request), too_many_attempts=True)
            return self.render_to_response(context, status=429)
        return super().post(request, *args, **kwargs)


class RegisterView(generics.CreateAPIView):
    """Create an account. Log in afterwards at /api/auth/token/."""

    serializer_class = RegisterSerializer
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_scope = "register"

    def perform_create(self, serializer):
        send_welcome_email(serializer.save(), self.request)


class LoginView(TokenObtainPairView):
    """Exchange a username and password for an access and refresh token."""

    throttle_scope = "login"
