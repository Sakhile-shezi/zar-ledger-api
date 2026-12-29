from decimal import Decimal

from django import template

register = template.Library()
SPACE = "\N{NO-BREAK SPACE}"


@register.filter
def amount(value) -> str:
    """1250.5 becomes 1 250.50."""
    return f"{value or Decimal(0):,.2f}".replace(",", SPACE)


@register.filter
def rand(value) -> str:
    return f"R{amount(value)}"


@register.filter
def rate(value) -> str:
    """Show 4 decimals, or up to 6 when the rate is small."""
    if value >= 1:
        return f"{value:.4f}"
    return f"{value:.6f}".rstrip("0")
