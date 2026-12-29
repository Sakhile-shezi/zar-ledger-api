from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AnalyticsSummaryView, TransactionViewSet

router = DefaultRouter()
router.register("transactions", TransactionViewSet, basename="transaction")

urlpatterns = [
    path("", include(router.urls)),
    path("analytics/summary/", AnalyticsSummaryView.as_view(), name="analytics-summary"),
]