import django_filters

from .models import Transaction


class TransactionFilter(django_filters.FilterSet):
    class Meta:
        model = Transaction
        fields = {
            "currency": ["exact"],
            "category": ["exact"],
            "is_public_holiday": ["exact"],
            "spent_on": ["exact", "gte", "lte"],
        }
