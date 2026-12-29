from django.contrib import admin

from .models import Transaction


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    """Transactions are created through the API, which looks up rates and holidays.

    Only the fields that don't affect those lookups can be edited here.
    """

    list_display = [
        "spent_on",
        "user",
        "category",
        "currency",
        "amount",
        "zar_amount",
        "is_public_holiday",
    ]
    list_filter = ["currency", "category", "is_public_holiday"]
    search_fields = ["description", "category", "user__username"]
    date_hierarchy = "spent_on"
    readonly_fields = [
        "user",
        "amount",
        "currency",
        "exchange_rate",
        "zar_amount",
        "spent_on",
        "is_public_holiday",
        "holiday_name",
        "created_at",
    ]

    def has_add_permission(self, request):
        return False
