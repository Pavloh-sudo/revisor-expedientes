"""El modelo dice de dónde salió cada dato; aquí se comprueba con código."""

import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher

MESES = {
    m: i
    for i, m in enumerate(
        "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre "
        "diciembre".split(),
        1,
    )
}
MESES |= {nombre[:3]: n for nombre, n in MESES.items()} | {"sept": 9}
# 7 de septiembre de 2026, 07-sep-2026, 7 sep. 2026, 1o de octubre del 2026
FECHA_CON_MES = re.compile(r"\b(\d{1,2})o?[\s/.-]+(?:de )?([a-z]{3,10})[\s/.-]+(?:del? )?(\d{4})\b")
RFC = re.compile(r"[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}")


def normalizar(texto):
    return " ".join(unicodedata.normalize("NFKC", texto).casefold().split())


def importes(texto):
    return {
        Decimal(n.replace(",", ""))
        for n in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", texto)
    }


def fechas(texto):
    texto = normalizar(texto)
    partes = [(a, m, d) for a, m, d in re.findall(r"\b(\d{4})-(\d\d)-(\d\d)\b", texto)]
    partes += [(a, m, d) for d, m, a in re.findall(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", texto)]
    partes += [(a, MESES[m], d) for d, m, a in FECHA_CON_MES.findall(texto) if m in MESES]
    halladas = set()
    for a, m, d in partes:
        try:
            halladas.add(date(int(a), int(m), int(d)))
        except ValueError:
            continue
    return halladas


def copiar_del_documento(valor, texto_origen):
    """Si el modelo copió mal un acento y el documento dice casi lo mismo, manda el documento."""
    if normalizar(valor) in normalizar(texto_origen):
        return valor
    palabras = texto_origen.split()
    n = len(valor.split())
    tramos = [" ".join(palabras[i : i + n]) for i in range(len(palabras) - n + 1)]
    parecido = {t: SequenceMatcher(None, valor, t, autojunk=False).ratio() for t in tramos}
    mejor = max(parecido, key=parecido.get, default="")
    return mejor if parecido.get(mejor, 0) >= 0.9 else valor


def comprobar(formato, valor, texto_origen, texto_pagina):
    """Devuelve el motivo por el que hay que revisar el dato, o "" si todo coincide."""
    if not texto_origen.strip() or texto_pagina is None:
        return "No se indicó de dónde salió."
    if normalizar(texto_origen) not in normalizar(texto_pagina):
        return "El texto citado no está en esa página."

    if formato == "dinero":
        try:
            coincide = Decimal(valor) in importes(texto_origen)
        except InvalidOperation:
            return "No es una cantidad válida."
    elif formato == "fecha":
        try:
            coincide = date.fromisoformat(valor) in fechas(texto_origen)
        except ValueError:
            return "No es una fecha válida."
    else:
        if formato == "rfc" and not RFC.fullmatch(valor):
            return "No tiene la forma de un RFC."
        coincide = normalizar(valor) in normalizar(texto_origen)
    return "" if coincide else "El valor no coincide con el texto citado."


def sin_acentos(texto):
    letras = unicodedata.normalize("NFKD", texto).casefold()
    return "".join(c for c in letras if not unicodedata.combining(c))
