from django.db.models import Count, Sum
from drf_spectacular.utils import extend_schema
from rest_framework import generics, viewsets
from rest_framework.response import Response

from .filters import TransactionFilter
from .models import Transaction
from .serializers import SummarySerializer, TransactionSerializer
from .services import get_derived_fields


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
        def value(name):
            if name in serializer.validated_data:
                return serializer.validated_data[name]
            if serializer.instance is not None:
                return getattr(serializer.instance, name)
            return Transaction._meta.get_field(name).get_default()

        return get_derived_fields(
            value("amount"), value("currency"), value("spent_on"), previous=serializer.instance
        )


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
