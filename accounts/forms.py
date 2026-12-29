from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm, UserCreationForm

from .emails import people_with_email

User = get_user_model()


class SignupForm(UserCreationForm):
    email = forms.EmailField(
        label="Email address",
        help_text="We'll send you a welcome email",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
        error_messages={
            "required": "Enter your email address.",
            "invalid": "Enter a full email address, such as name@example.com.",
        },
    )

    class Meta:
        model = User
        fields = ["username", "email"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = "Letters, numbers and @ . + - _ with no spaces"
        self.fields["password1"].help_text = "At least 8 characters, and not only numbers"
        self.fields["password2"].label = "Type the password again"
        self.fields["password2"].help_text = ""

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("That email already has an account. Log in instead.")
        return email


class ProfileForm(forms.ModelForm):
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
        error_messages={
            "required": "Enter your email address.",
            "invalid": "Enter a full email address, such as name@example.com.",
        },
    )

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email"]
        labels = {"first_name": "First name (optional)", "last_name": "Last name (optional)"}
        widgets = {
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "last_name": forms.TextInput(attrs={"autocomplete": "family-name"}),
        }

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another account already uses that email address.")
        return email


class ChangePasswordForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "Current password"
        self.fields["new_password1"].help_text = "At least 8 characters, and not only numbers"
        self.fields["new_password2"].label = "Type the new password again"
        self.fields["new_password2"].help_text = ""


class PeopleField(forms.ModelMultipleChoiceField):
    widget = forms.CheckboxSelectMultiple

    def label_from_instance(self, obj):
        return f"{obj.get_username()} ({obj.email})"


class EmailUsersForm(forms.Form):
    EVERYONE = "everyone"
    SELECTED = "selected"

    audience = forms.ChoiceField(
        choices=[(EVERYONE, "Everyone"), (SELECTED, "Selected people")],
        initial=EVERYONE,
        widget=forms.RadioSelect,
    )
    people = PeopleField(queryset=User.objects.none(), required=False)
    subject = forms.CharField(
        label="Subject", max_length=120, error_messages={"required": "Enter a subject."}
    )
    message = forms.CharField(
        label="Message",
        max_length=5000,
        help_text="Leave an empty line to start a new paragraph",
        widget=forms.Textarea(attrs={"rows": 9}),
        error_messages={"required": "Write a message."},
    )

    def __init__(self, *args, is_test=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_test = is_test
        self.fields["people"].queryset = people_with_email()

    def clean_subject(self):
        return " ".join(self.cleaned_data["subject"].split())

    def clean(self):
        data = super().clean()
        selected = data.get("audience") == self.SELECTED
        if selected and not self.is_test and "people" in data and not data["people"]:
            self.add_error("people", "Tick at least one person.")
        return data

    def addresses(self) -> list[str]:
        everyone = self.cleaned_data["audience"] == self.EVERYONE
        people = people_with_email() if everyone else self.cleaned_data["people"]
        return [person.email for person in people]
