from decimal import Decimal

from django.db.models import Count, Sum
from drf_spectacular.utils import extend_schema
from rest_framework import generics, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .filters import TransactionFilter
from .models import Transaction
from .serializers import SummarySerializer, TransactionSerializer
from .services import get_sa_holiday_name, get_zar_rate

# Largest value that fits in Transaction.zar_amount.
MAX_ZAR_AMOUNT = Decimal("9999999999.99")


class UserTransactionsMixin:
    """Limit every query to the signed-in user's own transactions."""

    queryset = Transaction.objects.none()
    filterset_class = TransactionFilter

    def get_queryset(self):
        return Transaction.objects.filter(user=self.request.user)


class TransactionViewSet(UserTransactionsMixin, viewsets.ModelViewSet):
    serializer_class = TransactionSerializer

    def perform_create(self, serializer):
        serializer.save(user=self.request.user, **self._derived_fields(serializer))

    def perform_update(self, serializer):
        serializer.save(**self._derived_fields(serializer))

    def _derived_fields(self, serializer) -> dict:
        """Work out the rand value and holiday details, only where they can change."""
        instance = serializer.instance
        data = serializer.validated_data

        def value(name):
            if name in data:
                return data[name]
            if instance is not None:
                return getattr(instance, name)
            return Transaction._meta.get_field(name).get_default()

        def changed(*names):
            return instance is None or any(
                value(name) != getattr(instance, name) for name in names
            )

        derived = {}
        if changed("amount", "currency", "spent_on"):
            rate = get_zar_rate(value("currency"), value("spent_on"))
            zar_amount = value("amount") * rate
            if zar_amount > MAX_ZAR_AMOUNT:
                raise ValidationError({"amount": "The rand value is too large."})
            derived["exchange_rate"] = rate.quantize(Decimal("0.000001"))
            derived["zar_amount"] = zar_amount.quantize(Decimal("0.01"))
        if changed("spent_on"):
            holiday_name = get_sa_holiday_name(value("spent_on"))
            derived["holiday_name"] = holiday_name
            derived["is_public_holiday"] = bool(holiday_name)
        return derived


class AnalyticsSummaryView(UserTransactionsMixin, generics.GenericAPIView):
    """Rand totals overall, per category, and for holidays versus normal days."""

    serializer_class = SummarySerializer
    pagination_class = None

    @extend_schema(filters=True)
    def get(self, request):
        transactions = self.filter_queryset(self.get_queryset())
        totals = {"total_zar": Sum("zar_amount"), "count": Count("id")}
        summary = {
            "total_zar": transactions.aggregate(total=Sum("zar_amount"))["total"] or 0,
            "by_category": transactions.values("category")
            .annotate(**totals)
            .order_by("-total_zar", "category"),
            "by_day_type": transactions.values("is_public_holiday")
            .annotate(**totals)
            .order_by("is_public_holiday"),
        }
        return Response(self.get_serializer(summary).data)
