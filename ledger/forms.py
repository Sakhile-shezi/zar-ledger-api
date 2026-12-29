import re
from decimal import Decimal, InvalidOperation

from django import forms
from django.utils import timezone

from .models import Transaction

CURRENCIES = [
    (
        "Most used",
        [
            ("ZAR", "ZAR: South African rand"),
            ("USD", "USD: US dollar"),
            ("EUR", "EUR: Euro"),
            ("GBP", "GBP: British pound"),
        ],
    ),
    (
        "Africa",
        [
            ("BWP", "BWP: Botswana pula"),
            ("EGP", "EGP: Egyptian pound"),
            ("GHS", "GHS: Ghanaian cedi"),
            ("KES", "KES: Kenyan shilling"),
            ("LSL", "LSL: Lesotho loti"),
            ("MUR", "MUR: Mauritian rupee"),
            ("MZN", "MZN: Mozambican metical"),
            ("NAD", "NAD: Namibian dollar"),
            ("NGN", "NGN: Nigerian naira"),
            ("SZL", "SZL: Swazi lilangeni"),
            ("TZS", "TZS: Tanzanian shilling"),
            ("UGX", "UGX: Ugandan shilling"),
            ("ZMW", "ZMW: Zambian kwacha"),
        ],
    ),
    (
        "Rest of the world",
        [
            ("AUD", "AUD: Australian dollar"),
            ("BRL", "BRL: Brazilian real"),
            ("CAD", "CAD: Canadian dollar"),
            ("CHF", "CHF: Swiss franc"),
            ("CNY", "CNY: Chinese yuan"),
            ("DKK", "DKK: Danish krone"),
            ("HKD", "HKD: Hong Kong dollar"),
            ("INR", "INR: Indian rupee"),
            ("JPY", "JPY: Japanese yen"),
            ("NOK", "NOK: Norwegian krone"),
            ("NZD", "NZD: New Zealand dollar"),
            ("SEK", "SEK: Swedish krona"),
            ("SGD", "SGD: Singapore dollar"),
            ("THB", "THB: Thai baht"),
            ("TRY", "TRY: Turkish lira"),
        ],
    ),
]
KNOWN_CURRENCIES = {code for _, group in CURRENCIES for code, _ in group}

CATEGORIES = [
    "Groceries",
    "Eating out",
    "Transport",
    "Housing",
    "Electricity and water",
    "Phone and internet",
    "Software",
    "Education",
    "Health",
    "Clothing",
    "Entertainment",
    "Travel",
    "Other",
]


def parse_amount(text: str) -> Decimal:
    """Read an amount the way people write it: 1250.50, 1 250,50, R1,250.50 or $25.

    Raises ValueError when the text isn't clearly one number.
    """
    number = re.sub(r"\s", "", text)
    number = re.sub(r"^[^\d.,-]+|[^\d.,]+$", "", number)  # Currency signs and letters.

    decimal_mark = ""
    if "," in number and "." in number:
        decimal_mark = max(",.", key=number.rfind)
    elif number.count(".") == 1:
        decimal_mark = "."
    elif number.count(",") == 1 and not re.fullmatch(r"-?[1-9]\d{0,2},\d{3}", number):
        decimal_mark = ","

    whole, _, cents = number.rpartition(decimal_mark) if decimal_mark else (number, "", "")
    if separators := re.findall(r"[.,]", whole):
        separator = separators[0]
        if not re.fullmatch(rf"-?\d{{1,3}}(\{separator}\d{{3}})+", whole):
            raise ValueError("Unclear separators")
        whole = whole.replace(separator, "")
    if not re.fullmatch(r"-?\d*", whole) or not re.fullmatch(r"\d*", cents):
        raise ValueError("Not a number")

    try:
        return Decimal(f"{whole}.{cents}" if cents else whole)
    except InvalidOperation as exc:
        raise ValueError("Not a number") from exc


class AmountField(forms.DecimalField):
    widget = forms.TextInput

    def to_python(self, value):
        if isinstance(value, str) and value.strip():
            try:
                value = parse_amount(value)
            except ValueError as exc:
                raise forms.ValidationError(self.error_messages["invalid"], "invalid") from exc
        return super().to_python(value)


class TransactionForm(forms.ModelForm):
    amount = AmountField(
        label="Amount",
        min_value=Decimal("0.01"),
        max_digits=12,
        decimal_places=2,
        help_text="For example 250 or 1250.50",
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
        error_messages={
            "required": "Enter how much you paid.",
            "invalid": "Enter the amount as a number, such as 250 or 1250.50.",
            "min_value": "Enter an amount above zero.",
            "max_decimal_places": "Use no more than 2 digits after the point, such as 1250.50.",
            "max_digits": "That amount is too large.",
            "max_whole_digits": "That amount is too large.",
        },
    )
    currency = forms.ChoiceField(label="Currency", initial="ZAR")
    spent_on = forms.DateField(
        label="Date you paid",
        help_text="Today or earlier",
        widget=forms.DateInput(attrs={"type": "date", "data-spell-out": ""}, format="%Y-%m-%d"),
        error_messages={
            "required": "Choose the date you paid.",
            "invalid": "Choose a date from the calendar.",
        },
    )
    category = forms.ChoiceField(
        label="Category", error_messages={"required": "Choose a category."}
    )
    description = forms.CharField(
        label="Note (optional)",
        help_text="Something to remember it by, such as the shop's name",
        max_length=255,
        required=False,
    )

    class Meta:
        model = Transaction
        fields = ["amount", "currency", "spent_on", "category", "description"]

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["spent_on"].initial = today
        self.fields["spent_on"].widget.attrs["max"] = today.isoformat()

        # Records made through the API can use currencies and categories not listed here.
        currencies = list(CURRENCIES)
        if self.instance.pk and self.instance.currency not in KNOWN_CURRENCIES:
            currencies.append(("Current", [(self.instance.currency, self.instance.currency)]))
        self.fields["currency"].choices = currencies

        used = user.transactions.order_by().values_list("category", flat=True).distinct()
        own = sorted(set(used) - set(CATEGORIES))
        self.fields["category"].choices = [("", "Choose one")] + [
            (name, name) for name in own + CATEGORIES
        ]

    def clean_spent_on(self):
        spent_on = self.cleaned_data["spent_on"]
        if spent_on > timezone.localdate():
            raise forms.ValidationError("That date is in the future. Choose today or earlier.")
        return spent_on
