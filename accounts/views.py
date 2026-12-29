from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Sum
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.generic import FormView, TemplateView
from rest_framework import generics, permissions
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView

from .emails import (
    MAX_RECIPIENTS,
    NotSent,
    people_with_email,
    send_announcement,
    send_welcome_email,
    test_address,
)
from .forms import ChangePasswordForm, EmailUsersForm, ProfileForm, SignupForm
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


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your details are saved.")
        return redirect("profile")
    context = {
        "form": form,
        "spending": request.user.transactions.aggregate(
            count=Count("id"), total=Sum("zar_amount")
        ),
    }
    return render(request, "accounts/profile.html", context)


class ChangePasswordPage(LoginRequiredMixin, auth_views.PasswordChangeView):
    template_name = "accounts/change_password.html"
    form_class = ChangePasswordForm
    success_url = reverse_lazy("profile")

    def form_valid(self, form):
        messages.success(self.request, "Your password is changed.")
        return super().form_valid(form)


@login_required
def email_users(request, is_test=False):
    """Let an admin email everyone, or the people they pick."""
    if not request.user.is_superuser:
        raise Http404
    if is_test and request.method != "POST":
        return redirect("email-users")

    form = EmailUsersForm(request.POST or None, is_test=is_test)
    context = {
        "form": form,
        "everyone": people_with_email().count(),
        "max_recipients": MAX_RECIPIENTS,
        "test_address": test_address(request.user),
    }
    if request.method == "POST" and form.is_valid():
        addresses = [context["test_address"]] if is_test else form.addresses()
        subject, message = form.cleaned_data["subject"], form.cleaned_data["message"]
        try:
            sent = send_announcement(addresses, subject, message, request)
        except NotSent as exc:
            context["problem"] = str(exc)
        else:
            if not is_test:
                people = "1 person" if sent == 1 else f"{sent} people"
                messages.success(request, f"Sent \u201c{subject}\u201d to {people}.")
                return redirect("email-users")
            context["test_sent"] = True
    return render(request, "accounts/email_users.html", context)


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
