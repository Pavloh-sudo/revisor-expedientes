from datetime import date
from decimal import Decimal, InvalidOperation

from django import template
from django.utils.formats import date_format

register = template.Library()


@register.filter
def como(valor, formato):
    """Muestra el valor según su formato; si no se puede, tal como llegó."""
    try:
        if formato == "dinero":
            return f"${Decimal(valor):,.2f}"
        if formato == "fecha":
            return date_format(date.fromisoformat(valor), r"j \d\e F \d\e Y").lower()
    except (InvalidOperation, ValueError):
        pass
    return valor
