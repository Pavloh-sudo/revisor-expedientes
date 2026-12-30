"""Encuentra páginas por significado y por palabras, y junta los dos resultados."""

import re

from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import F
from pgvector.django import CosineDistance

from ia import ErrorIA, ErrorTemporal, obtener_motor

from .comprobacion import sin_acentos
from .models import Documento, Fragmento
from .registro import registrar

CANDIDATOS = 20
# Constante usual de RRF: modera la ventaja de quedar en primer lugar.
SUAVIZADO = 60


def indexar(documento):
    """Guarda el vector de cada página que no lo tenga con el modelo actual."""
    motor = obtener_motor()
    faltan = list(documento.fragmentos.exclude(modelo_vector=motor.modelo_vectores))
    if not faltan:
        return
    titulo = f"{documento.nombre_tipo}, {documento.expediente}"
    textos = [(titulo, f.texto) for f in faltan]
    with registrar("indexar", motor.modelo_vectores, documento=documento) as anotar:
        vectores = anotar(motor.vectorizar_paginas(textos)).vectores
    for fragmento, vector in zip(faltan, vectores, strict=True):
        fragmento.vector, fragmento.modelo_vector = vector, motor.modelo_vectores
    Fragmento.objects.bulk_update(faltan, ["vector", "modelo_vector"])


def buscar(texto, expediente=None, limite=5, pregunta=None):
    """Páginas más útiles primero. Con `expediente`, solo las suyas."""
    paginas = Fragmento.objects.filter(documento__estado=Documento.Estado.LISTO)
    if expediente:
        paginas = paginas.filter(documento__expediente=expediente)
    puntos = {}
    for lista in (_por_palabras(paginas, texto), _por_significado(paginas, texto, pregunta)):
        for lugar, pk in enumerate(lista, 1):
            puntos[pk] = puntos.get(pk, 0) + 1 / (SUAVIZADO + lugar)
    mejores = sorted(puntos, key=puntos.get, reverse=True)[:limite]
    halladas = paginas.select_related("documento__expediente__tipo").defer("vector")
    por_pk = halladas.in_bulk(mejores)
    return [por_pk[pk] for pk in mejores if pk in por_pk]


def _por_palabras(paginas, texto):
    palabras = re.findall(r"\w+", sin_acentos(texto))
    if not palabras:
        return []
    consulta = SearchQuery(" or ".join(palabras), config="spanish", search_type="websearch")
    halladas = paginas.filter(palabras=consulta).annotate(
        puntaje=SearchRank(F("palabras"), consulta)
    )
    return halladas.order_by("-puntaje", "pk").values_list("pk", flat=True)[:CANDIDATOS]


def _por_significado(paginas, texto, pregunta):
    motor = obtener_motor()
    paginas = paginas.filter(modelo_vector=motor.modelo_vectores)
    if not paginas.exists():
        return []
    try:
        with registrar("buscar", motor.modelo_vectores, pregunta=pregunta) as anotar:
            vector = anotar(motor.vectorizar_consulta(texto)).vectores[0]
    except (ErrorIA, ErrorTemporal):
        return []  # quedan las palabras
    cercanas = paginas.order_by(CosineDistance("vector", vector), "pk")
    return cercanas.values_list("pk", flat=True)[:CANDIDATOS]
