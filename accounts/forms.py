from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm


class SignupForm(UserCreationForm):
    class Meta:
        model = get_user_model()
        fields = ["username"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = "Letters, numbers and @ . + - _ with no spaces"
        self.fields["password1"].help_text = "At least 8 characters, and not only numbers"
        self.fields["password2"].label = "Type the password again"
        self.fields["password2"].help_text = ""
