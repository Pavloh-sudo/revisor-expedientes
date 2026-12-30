from dataclasses import dataclass, field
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


# Tamaño de cada vector. Cambiarlo pide una migración y volver a indexar.
DIMENSIONES = 768


@dataclass(kw_only=True)
class Consumo:
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_estimado: Decimal = Decimal(0)


@dataclass
class Respuesta(Consumo):
    lectura: Lectura


@dataclass
class Vectores(Consumo):
    vectores: list[list[float]]


@dataclass
class Llamada:
    """El modelo pide usar una herramienta."""

    id: str
    nombre: str
    argumentos: dict


@dataclass
class Turno(Consumo):
    llamadas: list[Llamada]
    # Lo que el proveedor pide recibir de vuelta en el siguiente turno, tal como lo mandó.
    crudo: list = field(default_factory=list)


class Motor(Protocol):
    modelo: str
    modelo_vectores: str

    def leer(self, paginas: list[str], definicion: dict) -> Respuesta: ...

    def vectorizar_paginas(self, paginas: list[tuple[str, str]]) -> Vectores:
        """Cada página es (título, texto)."""

    def vectorizar_consulta(self, texto: str) -> Vectores: ...

    def conversar(
        self, instrucciones: str, historial: list[dict], herramientas: list[dict]
    ) -> Turno:
        """El modelo siempre elige una herramienta. `historial` lleva entradas de tres tipos:

        {"tipo": "persona", "texto"}, {"tipo": "modelo", "crudo"} y
        {"tipo": "resultado", "llamada": Llamada, "contenido", "error"}.
        """
