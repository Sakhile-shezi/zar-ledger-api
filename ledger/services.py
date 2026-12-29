"""Lookups against the external exchange-rate and public-holiday APIs."""

from datetime import date
from decimal import Decimal, InvalidOperation

import httpx
from django.core.cache import cache
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

FX_URL = "https://api.frankfurter.dev/v2/rate/{code}/zar"
HOLIDAYS_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/ZA"

ONE_DAY = 60 * 60 * 24

# Largest value that fits in Transaction.zar_amount.
MAX_ZAR_AMOUNT = Decimal("9999999999.99")


class UpstreamUnavailable(APIException):
    """An external API failed, so the request may succeed if retried."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "An external service is unavailable. Please try again later."
    default_code = "upstream_unavailable"


def _get(url: str, **kwargs) -> httpx.Response:
    return httpx.get(url, timeout=5.0, follow_redirects=True, **kwargs)


def _is_rejected_input(response: httpx.Response) -> bool:
    """True when the API says our input is the problem, not its own health."""
    return response.status_code in {400, 404, 422}


def get_zar_rate(currency: str, spent_on: date) -> Decimal:
    """Return how many rand one unit of `currency` was worth on `spent_on`."""
    code = currency.upper()
    if code == "ZAR":
        return Decimal("1.000000")

    cache_key = f"fx:{code}:ZAR:{spent_on.isoformat()}"
    cached = cache.get(cache_key)
    if cached is not None:
        return Decimal(cached)

    unavailable = "Unable to fetch the exchange rate right now."
    try:
        response = _get(
            FX_URL.format(code=code.lower()),
            params={"date": spent_on.isoformat()},
        )
        if _is_rejected_input(response):
            raise ValidationError(
                {"currency": f"No {code} to ZAR rate is available for {spent_on}."}
            )
        response.raise_for_status()
        rate = Decimal(str(response.json()["rate"]))
    except (httpx.HTTPError, InvalidOperation, KeyError, TypeError, ValueError) as exc:
        raise UpstreamUnavailable(unavailable) from exc

    if not rate.is_finite() or rate <= 0:
        raise UpstreamUnavailable(unavailable)

    cache.set(cache_key, str(rate), timeout=ONE_DAY)
    return rate


def get_sa_holiday_name(spent_on: date) -> str:
    """Return the South African public holiday on `spent_on`, or an empty string."""
    cache_key = f"holidays:ZA:{spent_on.year}"
    holidays = cache.get(cache_key)

    if holidays is None:
        try:
            response = _get(HOLIDAYS_URL.format(year=spent_on.year))
            if _is_rejected_input(response):
                raise ValidationError(
                    {"spent_on": f"No public holiday data for {spent_on.year}."}
                )
            response.raise_for_status()
            holidays = {item["date"]: item["localName"] for item in response.json()}
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise UpstreamUnavailable(
                "Unable to check South African public holidays right now."
            ) from exc

        cache.set(cache_key, holidays, timeout=ONE_DAY * 7)

    return holidays.get(spent_on.isoformat(), "")


def get_derived_fields(amount: Decimal, currency: str, spent_on: date, previous=None) -> dict:
    """Work out the rand value and holiday details of a transaction.

    Pass the saved transaction as `previous` when editing, so that only the parts
    affected by the edit are looked up again.
    """
    derived = {}
    date_changed = previous is None or spent_on != previous.spent_on

    if date_changed or (amount, currency) != (previous.amount, previous.currency):
        rate = get_zar_rate(currency, spent_on)
        zar_amount = amount * rate
        if zar_amount > MAX_ZAR_AMOUNT:
            raise ValidationError({"amount": "The rand value is too large."})
        derived["exchange_rate"] = rate.quantize(Decimal("0.000001"))
        derived["zar_amount"] = zar_amount.quantize(Decimal("0.01"))

    if date_changed:
        holiday_name = get_sa_holiday_name(spent_on)
        derived["holiday_name"] = holiday_name
        derived["is_public_holiday"] = bool(holiday_name)

    return derived
