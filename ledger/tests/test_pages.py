from datetime import timedelta
from decimal import Decimal

import httpx
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from ledger.forms import parse_amount
from ledger.models import Transaction

from .test_api import LedgerTestCase


class ParseAmountTests(SimpleTestCase):
    def test_reads_common_ways_of_writing_an_amount(self):
        cases = {
            "250": "250",
            "1250.50": "1250.50",
            "1250,50": "1250.50",
            "1 250,50": "1250.50",
            "1,250.50": "1250.50",
            "1.250,50": "1250.50",
            "1,250": "1250",
            "1,250,000": "1250000",
            "1.250.000": "1250000",
            "0,125": "0.125",
            "R 99,99": "99.99",
            "$25": "25",
            "25 USD": "25",
            ".5": "0.5",
            "-5": "-5",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_amount(text), Decimal(expected))

    def test_refuses_to_guess(self):
        for text in ("abc", "", "1.2.3", "12,34,5", "1,2.50", "1e5", "10-20", "5 or 6", "R"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_amount(text)


class PageTestCase(LedgerTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(None)
        self.client.force_login(self.user)
        self.page = reverse("transactions")

    def submit(self, url=None, **overrides):
        data = {
            "amount": "25",
            "currency": "USD",
            "spent_on": "2026-12-16",
            "category": "Software",
            "description": "Cloud hosting",
            **overrides,
        }
        return self.client.post(url or self.page, data, follow=True)


class TransactionPageTests(PageTestCase):
    def test_adding_shows_the_result_in_rand(self):
        response = self.submit()
        self.assertContains(response, "Saved R440.74 for Software.")
        self.assertContains(response, "public holiday: Day of Reconciliation")
        self.assertEqual(Transaction.objects.get().user, self.user)

    def test_forgiving_about_how_amounts_are_typed(self):
        self.submit(amount="R 1 250,50", currency="ZAR")
        self.assertEqual(Transaction.objects.get().zar_amount, Decimal("1250.50"))

    def test_mistakes_are_explained_and_input_is_kept(self):
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        cases = [
            ({"amount": ""}, "Enter how much you paid."),
            ({"amount": "abc"}, "Enter the amount as a number"),
            ({"amount": "0"}, "Enter an amount above zero."),
            ({"amount": "-5"}, "Enter an amount above zero."),
            ({"amount": "1.234"}, "no more than 2 digits after the point"),
            ({"amount": "99999999999"}, "That amount is too large."),
            ({"amount": "9999999999"}, "The rand value is too large."),
            ({"spent_on": tomorrow}, "That date is in the future."),
            ({"spent_on": "16/12/2026x"}, "Choose a date from the calendar."),
            ({"category": ""}, "Choose a category."),
        ]
        for data, message in cases:
            with self.subTest(**data):
                response = self.submit(**data)
                self.assertContains(response, message)
                self.assertContains(response, 'value="Cloud hosting"')
        self.assertFalse(Transaction.objects.exists())

    def test_outage_and_missing_rate_are_explained(self):
        self.fx = httpx.ConnectError("down")
        self.assertContains(self.submit(), "Nothing was saved. Try again in a minute.")
        self.fx = httpx.Response(404, request=httpx.Request("GET", "https://test"))
        self.assertContains(self.submit(), "No USD to ZAR rate is available")
        self.assertFalse(Transaction.objects.exists())

    def test_edit(self):
        self.submit()
        pk = Transaction.objects.get().pk
        url = reverse("edit-transaction", args=[pk])
        self.assertContains(self.client.get(url), 'value="2026-12-16"')

        self.http_get.reset_mock()
        self.submit(url, description="Server")
        self.http_get.assert_not_called()

        self.submit(url, amount="50", spent_on="2026-12-15")
        saved = Transaction.objects.get()
        self.assertEqual(saved.zar_amount, Decimal("881.48"))
        self.assertFalse(saved.is_public_holiday)

    def test_edit_keeps_currency_and_category_added_through_the_api(self):
        item = Transaction.objects.create(
            user=self.user, amount=5, currency="ISK", exchange_rate="0.13", zar_amount="0.65",
            category="Fish", spent_on="2026-12-15",
        )
        response = self.client.get(reverse("edit-transaction", args=[item.pk]))
        self.assertContains(response, '<option value="ISK" selected>')
        self.assertContains(response, '<option value="Fish" selected>')

    def test_delete_asks_first(self):
        self.submit()
        url = reverse("delete-transaction", args=[Transaction.objects.get().pk])
        self.assertContains(self.client.get(url), "Delete this transaction?")
        self.assertTrue(Transaction.objects.exists())
        self.assertContains(self.client.post(url, follow=True), "Deleted R440.74")
        self.assertFalse(Transaction.objects.exists())

    def test_pages_are_private(self):
        self.submit()
        pk = Transaction.objects.get().pk
        self.client.force_login(get_user_model().objects.create_user("sipho"))
        self.assertNotContains(self.client.get(self.page), "Cloud hosting")
        for name in ("edit-transaction", "delete-transaction"):
            url = reverse(name, args=[pk])
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url).status_code, 404)

        self.client.logout()
        for url in (self.page, reverse("summary")):
            self.assertRedirects(
                self.client.get(url), f"{reverse('rest_framework:login')}?next={url}"
            )


class MonthAndSummaryTests(PageTestCase):
    def setUp(self):
        super().setUp()
        self.submit(currency="ZAR", amount="100", category="Groceries")
        self.submit(currency="ZAR", amount="1300", category="Travel", spent_on="2026-11-02")

    def test_month_filter(self):
        response = self.client.get(self.page, {"month": "2026-11"})
        self.assertEqual(response.context["total"], 1300)
        self.assertContains(response, "Total for November 2026")
        for value in ("nonsense", "2026-13", ""):
            response = self.client.get(self.page, {"month": value})
            self.assertEqual(response.context["total"], 1400)
        self.assertContains(self.client.get(self.page, {"month": "2020-01"}), "Nothing recorded")

    def test_summary(self):
        response = self.client.get(reverse("summary"))
        self.assertContains(response, "R1\N{NO-BREAK SPACE}400.00")
        rows = [(r["category"], r["share"]) for r in response.context["categories"]]
        self.assertEqual(rows, [("Travel", 93), ("Groceries", 7)])
        self.assertEqual(response.context["holidays"]["total"], 100)

    def test_empty_summary(self):
        Transaction.objects.all().delete()
        self.assertContains(self.client.get(reverse("summary")), "add some spending")

    def test_bars_are_relative_to_the_biggest_category(self):
        response = self.client.get(reverse("summary"))
        self.assertEqual([r["bar"] for r in response.context["categories"]], [100, 8])

    def test_this_month_ignores_older_spending_and_the_filter(self):
        today = timezone.localdate().isoformat()
        self.submit(currency="ZAR", amount="7", spent_on=today)
        expected = sum(
            item.zar_amount
            for item in Transaction.objects.all()
            if item.spent_on.isoformat()[:7] == today[:7]
        )
        response = self.client.get(self.page, {"month": "2026-11"})
        self.assertEqual(response.context["this_month_total"], expected)
