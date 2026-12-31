"""Deja constancia de cada llamada a la IA: modelo, consumo, costo, tiempo y error."""

import time
from contextlib import contextmanager
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from ia import ErrorIA

from .models import LlamadaIA


class LimiteDiario(ErrorIA):
    """El tope es para todas las cuentas juntas: protege la llave, no a una persona."""


def gastado_hoy():
    inicio = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    hoy = LlamadaIA.objects.filter(creada__gte=inicio)
    return hoy.aggregate(suma=Sum("costo_estimado"))["suma"] or Decimal(0)


@contextmanager
def registrar(motivo, modelo, documento=None, pregunta=None):
    """Dentro del bloque se le pasa a `anotar` la respuesta del motor."""
    if gastado_hoy() >= settings.LIMITE_DIARIO_USD:
        raise LimiteDiario("Se llegó al límite de uso de la IA por hoy. Vuelve mañana.")
    duena = documento.expediente if documento else pregunta
    llamada = LlamadaIA(
        motivo=motivo,
        modelo=modelo,
        documento=documento,
        pregunta=pregunta,
        cuenta_id=duena and duena.dueno_id,
    )
    inicio = time.monotonic()

    def anotar(respuesta):
        llamada.tokens_entrada = respuesta.tokens_entrada
        llamada.tokens_salida = respuesta.tokens_salida
        llamada.costo_estimado = respuesta.costo_estimado
        return respuesta

    try:
        yield anotar
    except Exception as e:
        llamada.error = f"{type(e).__name__}: {e}"[:300]
        raise
    finally:
        llamada.duracion_ms = int((time.monotonic() - inicio) * 1000)
        llamada.save()
