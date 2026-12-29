"""The web pages people use. Programs use the API in views.py instead."""

from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.http import require_GET
from rest_framework.exceptions import ValidationError

from .forms import TransactionForm
from .services import UpstreamUnavailable, get_derived_fields
from .templatetags.money import amount, rand

PAGE_SIZE = 25


def _save(form: TransactionForm, user, previous=None):
    """Save a valid form. Returns None, with errors on the form, if a lookup fails."""
    data = form.cleaned_data
    try:
        derived = get_derived_fields(
            data["amount"], data["currency"], data["spent_on"], previous=previous
        )
    except ValidationError as exc:
        for field, errors in exc.detail.items():
            form.add_error(field, [str(error) for error in _as_list(errors)])
        return None
    except UpstreamUnavailable as exc:
        form.add_error(None, f"{exc.detail} Nothing was saved. Try again in a minute.")
        return None

    transaction = form.save(commit=False)
    transaction.user = user
    for name, value in derived.items():
        setattr(transaction, name, value)
    transaction.save()
    return transaction


def _as_list(errors):
    return errors if isinstance(errors, list) else [errors]


def _describe(transaction) -> str:
    text = f"Saved {rand(transaction.zar_amount)} for {transaction.category}."
    if transaction.currency != "ZAR":
        text += (
            f" You paid {transaction.currency} {amount(transaction.amount)},"
            " converted at that day's rate."
        )
    if transaction.is_public_holiday:
        day = date_format(transaction.spent_on, "j F Y")
        text += f" {day} was a public holiday: {transaction.holiday_name}."
    return text


def _filter_by_month(request):
    """Return the user's transactions, the months they can pick, and the picked month."""
    transactions = request.user.transactions.all()
    months = list(transactions.dates("spent_on", "month", order="DESC"))
    try:
        month = date.fromisoformat(f"{request.GET.get('month', '')}-01")
    except ValueError:
        month = None
    if month:
        transactions = transactions.filter(
            spent_on__year=month.year, spent_on__month=month.month
        )
    return transactions, months, month


@login_required
def transactions(request):
    form = TransactionForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        saved = _save(form, request.user)
        if saved:
            messages.success(request, _describe(saved))
            return redirect("transactions")

    items, months, month = _filter_by_month(request)
    today = timezone.localdate()
    this_month = request.user.transactions.filter(
        spent_on__year=today.year, spent_on__month=today.month
    )
    context = {
        "form": form,
        "today": today,
        "this_month_total": this_month.aggregate(total=Sum("zar_amount"))["total"],
        "months": months,
        "month": month,
        "page": Paginator(items, PAGE_SIZE).get_page(request.GET.get("page")),
        "total": items.aggregate(total=Sum("zar_amount"))["total"],
    }
    return render(request, "ledger/transactions.html", context)


@login_required
def edit_transaction(request, pk):
    previous = get_object_or_404(request.user.transactions, pk=pk)
    # The form changes its own copy, so `previous` keeps the saved values.
    instance = get_object_or_404(request.user.transactions, pk=pk)
    form = TransactionForm(request.POST or None, instance=instance, user=request.user)
    if request.method == "POST" and form.is_valid():
        saved = _save(form, request.user, previous=previous)
        if saved:
            messages.success(request, _describe(saved))
            return redirect("transactions")
    return render(request, "ledger/edit.html", {"form": form, "transaction": previous})


@login_required
def delete_transaction(request, pk):
    transaction = get_object_or_404(request.user.transactions, pk=pk)
    if request.method == "POST":
        text = f"Deleted {rand(transaction.zar_amount)} for {transaction.category}."
        transaction.delete()
        messages.success(request, text)
        return redirect("transactions")
    return render(request, "ledger/delete.html", {"transaction": transaction})


@login_required
@require_GET
def summary(request):
    items, months, month = _filter_by_month(request)
    totals = {"total": Sum("zar_amount"), "count": Count("id")}
    overall = items.aggregate(**totals)
    categories = list(items.order_by().values("category").annotate(**totals).order_by("-total"))
    for row in categories:
        row["share"] = round(100 * row["total"] / overall["total"])
        # Bars are drawn relative to the biggest category, which fills the row.
        row["bar"] = max(1, round(100 * row["total"] / categories[0]["total"]))
    context = {
        "months": months,
        "month": month,
        "overall": overall,
        "categories": categories,
        "holidays": items.filter(is_public_holiday=True).aggregate(**totals),
        "other_days": items.filter(is_public_holiday=False).aggregate(**totals),
    }
    return render(request, "ledger/summary.html", context)
