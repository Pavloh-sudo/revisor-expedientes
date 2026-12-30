from django.conf import settings

from .base import ErrorIA, ErrorTemporal, Lectura, Motor, Respuesta

__all__ = ["ErrorIA", "ErrorTemporal", "Lectura", "Motor", "Respuesta", "obtener_motor"]


def obtener_motor() -> Motor:
    """Con llave, Gemini; sin llave, el simulado."""
    if settings.GEMINI_API_KEY:
        from .gemini import MotorGemini

        return MotorGemini(settings.GEMINI_API_KEY, settings.GEMINI_MODEL)
    from .simulado import MotorSimulado

    return MotorSimulado()
