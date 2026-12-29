from datetime import timedelta
from typing import Any
from unittest.mock import patch

import httpx
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from ledger.models import Transaction

HOLIDAYS = [{"date": "2026-12-16", "localName": "Day of Reconciliation"}]


def reply(status=200, json=None):
    return httpx.Response(status, json=json, request=httpx.Request("GET", "https://test"))


class LedgerTestCase(APITestCase):
    """Replaces both external APIs, so the tests never touch the network."""

    client: Any  # REST Framework's APIClient, which editors mistake for Django's Client

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.fx = reply(json={"rate": 17.6296})
        self.holidays = reply(json=HOLIDAYS)
        patcher = patch("ledger.services.httpx.get", side_effect=self.fake_get)
        self.http_get = patcher.start()
        self.addCleanup(patcher.stop)

        self.user = get_user_model().objects.create_user("thandi", password="pass-1234")
        self.client.force_authenticate(self.user)
        self.url = reverse("transaction-list")

    def fake_get(self, url, **kwargs):
        result = self.fx if "frankfurter" in url else self.holidays
        if isinstance(result, Exception):
            raise result
        return result

    def create(self, **overrides):
        payload = {
            "amount": "25.00",
            "currency": "USD",
            "category": "Software",
            "spent_on": "2026-12-16",
            **overrides,
        }
        return self.client.post(self.url, payload, format="json")

    def detail(self, pk):
        return reverse("transaction-detail", args=[pk])


class CreateTests(LedgerTestCase):
    def test_converts_to_rand_and_flags_holiday(self):
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["exchange_rate"], "17.629600")
        self.assertEqual(response.data["zar_amount"], "440.74")
        self.assertTrue(response.data["is_public_holiday"])
        self.assertEqual(response.data["holiday_name"], "Day of Reconciliation")
        self.assertEqual(Transaction.objects.get().user, self.user)

    def test_ordinary_day_is_not_a_holiday(self):
        response = self.create(spent_on="2026-12-15")
        self.assertFalse(response.data["is_public_holiday"])
        self.assertEqual(response.data["holiday_name"], "")

    def test_rand_needs_no_exchange_rate(self):
        self.fx = httpx.ConnectError("down")
        response = self.create(currency="zar")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["currency"], "ZAR")
        self.assertEqual(response.data["zar_amount"], "25.00")

    def test_currency_defaults_to_usd(self):
        payload = {"amount": "1", "category": "Misc", "spent_on": "2026-12-15"}
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.data["currency"], "USD")

    def test_computed_fields_cannot_be_set_by_the_client(self):
        response = self.create(zar_amount="1.00", exchange_rate="1")
        self.assertEqual(response.data["zar_amount"], "440.74")

    def test_rejects_bad_input(self):
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        cases = [
            ("amount", "0"),
            ("amount", "-5"),
            ("amount", "9999999999.99"),  # fits the field, but not once in rand
            ("currency", "US1"),
            ("currency", "ééé"),
            ("spent_on", tomorrow),
        ]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                response = self.create(**{field: value})
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
        self.assertFalse(Transaction.objects.exists())

    def test_lookups_are_cached(self):
        self.create()
        self.create()
        self.assertEqual(self.http_get.call_count, 2)  # one rate, one holiday list


class ExternalApiFailureTests(LedgerTestCase):
    def test_unknown_currency_is_a_client_error(self):
        for status in (400, 404, 422):
            with self.subTest(status=status):
                self.fx = reply(status)
                response = self.create(currency="XXX")
                self.assertEqual(response.status_code, 400)
                self.assertIn("currency", response.data)

    def test_rate_outage_returns_503(self):
        failures = [
            httpx.ConnectError("down"),
            reply(500),
            reply(429),
            reply(json={}),
            reply(json=[]),
            reply(json={"rate": "n/a"}),
            reply(json={"rate": 0}),
            reply(json={"rate": "NaN"}),
        ]
        for failure in failures:
            with self.subTest(failure=failure):
                self.fx = failure
                self.assertEqual(self.create().status_code, 503)

    def test_holiday_outage_returns_503(self):
        for failure in (httpx.ReadTimeout("slow"), reply(500), reply(json=["bad"])):
            with self.subTest(failure=failure):
                self.holidays = failure
                self.assertEqual(self.create().status_code, 503)

    def test_redirects_are_followed(self):
        self.create()
        for call in self.http_get.call_args_list:
            self.assertTrue(call.kwargs["follow_redirects"])


class UpdateTests(LedgerTestCase):
    def setUp(self):
        super().setUp()
        self.pk = self.create().data["id"]
        cache.clear()
        self.http_get.reset_mock()

    def patch_transaction(self, **data):
        return self.client.patch(self.detail(self.pk), data, format="json")

    def test_editing_text_makes_no_external_calls(self):
        response = self.patch_transaction(description="Fixed a typo")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["zar_amount"], "440.74")
        self.http_get.assert_not_called()

    def test_changing_amount_recalculates_rand(self):
        response = self.patch_transaction(amount="50.00")
        self.assertEqual(response.data["zar_amount"], "881.48")
        self.assertTrue(response.data["is_public_holiday"])

    def test_changing_date_rechecks_holiday(self):
        response = self.patch_transaction(spent_on="2026-12-15")
        self.assertFalse(response.data["is_public_holiday"])
        self.assertEqual(response.data["holiday_name"], "")


class AccessTests(LedgerTestCase):
    def test_anonymous_users_are_rejected(self):
        self.client.force_authenticate(None)
        for name in ("transaction-list", "analytics-summary"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 401)

    def test_users_cannot_reach_each_others_transactions(self):
        pk = self.create().data["id"]
        other = get_user_model().objects.create_user("sipho", password="pass-1234")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(self.url).data["count"], 0)
        for method in ("get", "patch", "delete"):
            response = getattr(self.client, method)(self.detail(pk))
            self.assertEqual(response.status_code, 404)
        summary = self.client.get(reverse("analytics-summary"))
        self.assertEqual(summary.data["total_zar"], "0.00")

    def test_jwt_login(self):
        self.client.force_authenticate(None)
        token = self.client.post(
            reverse("token_obtain_pair"),
            {"username": "thandi", "password": "pass-1234"},
        ).data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_session_login(self):
        self.client.force_authenticate(None)
        self.client.login(username="thandi", password="pass-1234")
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_public_pages(self):
        self.client.force_authenticate(None)
        for name in ("home", "signup", "api-docs", "api-schema"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)


class FilterAndSummaryTests(LedgerTestCase):
    def setUp(self):
        super().setUp()
        self.create(currency="ZAR", amount="100.10")
        self.create(currency="ZAR", amount="50.20", spent_on="2026-12-15")
        self.create(currency="ZAR", amount="10.00", category="Food", spent_on="2026-11-02")

    def test_filters(self):
        cases = {
            "category=Food": 1,
            "is_public_holiday=true": 1,
            "spent_on__gte=2026-12-01": 2,
            "spent_on__gte=2026-11-01&spent_on__lte=2026-11-30": 1,
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                response = self.client.get(f"{self.url}?{query}")
                self.assertEqual(response.data["count"], expected)

    def test_summary(self):
        data = self.client.get(reverse("analytics-summary")).json()
        self.assertEqual(
            data,
            {
                "total_zar": "160.30",
                "by_category": [
                    {"category": "Software", "total_zar": "150.30", "count": 2},
                    {"category": "Food", "total_zar": "10.00", "count": 1},
                ],
                "by_day_type": [
                    {"is_public_holiday": False, "total_zar": "60.20", "count": 2},
                    {"is_public_holiday": True, "total_zar": "100.10", "count": 1},
                ],
            },
        )

    def test_summary_can_be_filtered_by_date(self):
        url = reverse("analytics-summary")
        self.assertEqual(
            self.client.get(f"{url}?spent_on__lte=2026-11-30").data["total_zar"], "10.00"
        )
        self.assertEqual(self.client.get(f"{url}?spent_on__lte=nope").status_code, 400)
