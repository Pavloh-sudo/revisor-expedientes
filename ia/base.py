from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from pydantic import BaseModel, Field


class ErrorIA(Exception):
    """Fallo definitivo. El mensaje se muestra a la persona."""


class ErrorTemporal(Exception):
    """Límite de uso o caída del servicio: vale la pena reintentar."""


class CampoLeido(BaseModel):
    campo: str = Field(description="Clave del campo, tal como se pidió.")
    valor: str = Field(description="Fechas como AAAA-MM-DD; cantidades como 1234.50.")
    pagina: int = Field(description="Número de página donde aparece.")
    texto_origen: str = Field(description="Copia exacta y breve del texto que contiene el valor.")


class Lectura(BaseModel):
    tipo: str = Field(description="Clave del tipo de documento, o «desconocido».")
    campos: list[CampoLeido]


@dataclass
class Respuesta:
    lectura: Lectura
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_estimado: Decimal = Decimal(0)


class Motor(Protocol):
    modelo: str

    def leer(self, paginas: list[str], definicion: dict) -> Respuesta: ...
