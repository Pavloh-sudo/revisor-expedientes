"""Deja constancia de cada llamada a la IA: modelo, consumo, costo, tiempo y error."""

import time
from contextlib import contextmanager

from .models import LlamadaIA


@contextmanager
def registrar(motivo, modelo, documento=None, pregunta=None):
    """Dentro del bloque se le pasa a `anotar` la respuesta del motor."""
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
