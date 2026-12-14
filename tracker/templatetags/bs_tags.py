from datetime import date, datetime

from django import template

from tracker.bs_utils import BS_MONTH_NAMES, ad_to_bs

register = template.Library()


def _coerce_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


@register.filter
def to_bs(ad_date):
    """Convert an AD date to '29 Mangsir 2083'."""
    coerced = _coerce_date(ad_date)
    if coerced is None:
        return ''
    bs = ad_to_bs(coerced)
    month_name = BS_MONTH_NAMES.get(bs.month, str(bs.month))
    return f'{bs.day} {month_name} {bs.year}'


@register.filter
def to_bs_short(ad_date):
    """Convert an AD date to '29 Mangsir'."""
    coerced = _coerce_date(ad_date)
    if coerced is None:
        return ''
    bs = ad_to_bs(coerced)
    month_name = BS_MONTH_NAMES.get(bs.month, str(bs.month))
    return f'{bs.day} {month_name}'


@register.filter
def eq(value, arg):
    """Equality comparison filter immune to HTML auto-formatters stripping spaces around ==."""
    return value == arg
