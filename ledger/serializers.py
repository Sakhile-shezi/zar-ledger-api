from django.utils import timezone
from rest_framework import serializers

from .models import Transaction


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = [
            "id",
            "amount",
            "currency",
            "exchange_rate",
            "zar_amount",
            "category",
            "description",
            "spent_on",
            "is_public_holiday",
            "holiday_name",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "exchange_rate",
            "zar_amount",
            "is_public_holiday",
            "holiday_name",
            "created_at",
        ]

    def validate_currency(self, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not (cleaned.isascii() and cleaned.isalpha()):
            raise serializers.ValidationError(
                "Use a 3-letter ISO currency code (e.g., USD, EUR, ZAR)."
            )
        return cleaned

    def validate_spent_on(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("The date cannot be in the future.")
        return value


class CategoryTotalSerializer(serializers.Serializer):
    category = serializers.CharField()
    total_zar = serializers.DecimalField(max_digits=20, decimal_places=2)
    count = serializers.IntegerField()


class DayTypeTotalSerializer(serializers.Serializer):
    is_public_holiday = serializers.BooleanField()
    total_zar = serializers.DecimalField(max_digits=20, decimal_places=2)
    count = serializers.IntegerField()


class SummarySerializer(serializers.Serializer):
    total_zar = serializers.DecimalField(max_digits=20, decimal_places=2)
    by_category = CategoryTotalSerializer(many=True)
    by_day_type = DayTypeTotalSerializer(many=True)
