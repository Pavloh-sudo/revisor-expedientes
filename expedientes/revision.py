"""Revisa un expediente con reglas. Aquí no participa el modelo de IA."""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .comprobacion import RFC, importes
from .models import DatoExtraido, Decision, Documento, Expediente, Observacion
from .templatetags.formato import como

ALTA, MEDIA = Observacion.Gravedad.ALTA, Observacion.Gravedad.MEDIA


@dataclass
class Valor:
    documento: Documento
    nombre_documento: str
    campo: dict
    texto: str

    @property
    def origen(self):
        return {"documento": self.documento.pk, "campo": self.campo["clave"]}

    @property
    def comparable(self):
        """Igual aunque cambien acentos, signos, mayúsculas o ceros."""
        if self.campo["formato"] == "dinero":
            return Decimal(self.texto).normalize()
        if self.campo["formato"] == "fecha":
            return date.fromisoformat(self.texto)
        letras = unicodedata.normalize("NFKD", self.texto).casefold()
        letras = "".join(c for c in letras if not unicodedata.combining(c)).replace(".", "")
        return " ".join(re.sub(r"[^\w&]+", " ", letras).split())

    def __str__(self):
        return f"{self.nombre_documento}: {como(self.texto, self.campo['formato'])}"


@dataclass
class Hallazgo:
    regla: str
    gravedad: int
    titulo: str
    detalle: str = ""
    origenes: list = field(default_factory=list)
    comparado: list = field(default_factory=list)

    @property
    def huella(self):
        partes = [self.regla, self.origenes, [str(c) for c in self.comparado]]
        return hashlib.sha256(json.dumps(partes, sort_keys=True).encode()).hexdigest()


def evaluar(definicion, documentos, hoy):
    """`documentos`: los ya leídos, del más viejo al más nuevo, con sus datos."""
    valores, hallazgos = {}, []
    for esperado in definicion["documentos"]:
        clave, nombre = esperado["clave"], esperado["nombre"]
        del_tipo = [d for d in documentos if d.tipo == clave]
        if not del_tipo:
            hallazgos.append(Hallazgo(f"falta:{clave}", ALTA, f"Falta: {nombre}"))
            continue
        if len(del_tipo) > 1:
            nombres = ", ".join(d.nombre for d in del_tipo)
            hallazgos.append(
                Hallazgo(
                    f"repetido:{clave}",
                    MEDIA,
                    f"Hay {len(del_tipo)} documentos de tipo {nombre}",
                    f"{nombres}. Se usan los datos del último.",
                    comparado=[d.pk for d in del_tipo],
                )
            )
        hallazgos += _leer_datos(del_tipo[-1], esperado, valores)

    for d in documentos:
        if not d.tipo:
            hallazgos.append(
                Hallazgo("sin-tipo", MEDIA, f"No se reconoció {d.nombre}", comparado=[d.pk])
            )
    for regla in definicion.get("reglas", []):
        hallazgos += OPERACIONES[regla["tipo"]](regla, valores, hoy)
    return hallazgos


def _leer_datos(documento, esperado, valores):
    """Guarda en `valores` los datos confiables; los demás se vuelven hallazgos."""
    datos = {d.campo: d for d in documento.datos.all()}
    for campo in esperado["campos"]:
        dato = datos.get(campo["clave"])
        ruta = f"{esperado['clave']}.{campo['clave']}"
        origen = {"documento": documento.pk, "campo": campo["clave"]}
        if dato is None:
            titulo = f"{campo['nombre']}: no aparece en {esperado['nombre']}"
            yield Hallazgo(f"sin-dato:{ruta}", MEDIA, titulo, origenes=[origen])
        elif not dato.comprobado:
            yield Hallazgo(
                f"dudoso:{ruta}",
                MEDIA,
                f"{campo['nombre']}: revisa el dato en {esperado['nombre']}",
                dato.motivo,
                [origen],
                [dato.valor],
            )
        else:
            valores[ruta] = Valor(documento, esperado["nombre"], campo, dato.valor)


def _hallazgo(regla, titulo, usados, detalle=""):
    return Hallazgo(
        regla,
        ALTA,
        titulo,
        detalle or "\n".join(map(str, usados)),
        [v.origen for v in usados],
        [v.comparable for v in usados],
    )


def _iguales(regla, valores, _hoy):
    presentes = [valores[r] for r in regla["campos"] if r in valores]
    for otro in presentes[1:]:
        referencia = presentes[0]
        if otro.comparable != referencia.comparable:
            yield _hallazgo(
                f"{regla['clave']}:{otro.documento.tipo}",
                f"{otro.campo['nombre']}: no coincide",
                [otro, referencia],
            )


def _suma(regla, valores, _hoy):
    rutas = [*regla["partes"], regla["total"]]
    if not all(r in valores for r in rutas):
        return
    *partes, total = [valores[r] for r in rutas]
    suma = sum(Decimal(p.texto) for p in partes)
    if abs(suma - Decimal(total.texto)) > Decimal("0.01"):
        nombres = " más ".join(p.campo["nombre"] for p in partes)
        yield _hallazgo(
            regla["clave"],
            f"{total.nombre_documento}: la suma no cuadra",
            [total, *partes],
            f"{nombres} da {como(suma, 'dinero')}, "
            f"pero el total dice {como(total.texto, 'dinero')}.",
        )


def _vigente(regla, valores, hoy):
    valor = valores.get(regla["campo"])
    contra = valores.get(regla.get("al"))
    if not valor or (regla.get("al") and not contra):
        return
    if valor.comparable < (contra.comparable if contra else hoy):
        detalle = f"Venció el {como(valor.texto, 'fecha')}"
        if contra:
            detalle += f", antes de la fecha de {contra}"
        yield _hallazgo(
            regla["clave"],
            f"{valor.nombre_documento}: fuera de vigencia",
            [valor, contra] if contra else [valor],
            f"{detalle}.",
        )


OPERACIONES = {"iguales": _iguales, "suma": _suma, "vigente": _vigente}


@transaction.atomic
def revisar(expediente_id):
    """Actualiza las observaciones y conserva las decisiones. Falso si aún hay lecturas."""
    expediente = Expediente.objects.select_for_update(of=("self",)).select_related("tipo")
    expediente = expediente.get(pk=expediente_id)
    documentos = list(expediente.documentos.prefetch_related("datos"))
    if any(d.en_proceso for d in documentos):
        return False  # el último en terminar hará la revisión
    leidos = [d for d in documentos if d.estado == Documento.Estado.LISTO]
    hallazgos = {
        h.huella: h for h in evaluar(expediente.tipo.definicion, leidos, timezone.localdate())
    }

    anteriores = expediente.observaciones.exclude(huella__in=hallazgos)
    anteriores.filter(decisiones__isnull=True).delete()
    anteriores.update(vigente=False)
    for huella, h in hallazgos.items():
        expediente.observaciones.update_or_create(
            huella=huella,
            defaults={
                "regla": h.regla,
                "gravedad": h.gravedad,
                "titulo": h.titulo[:200],
                "detalle": h.detalle,
                "origenes": h.origenes,
                "vigente": True,
            },
        )
    return True


class DecisionNoValida(Exception):
    """El mensaje se muestra a la persona."""


ESTADO_TRAS = {
    Decision.Accion.ACEPTAR: Observacion.Estado.ACEPTADA,
    Decision.Accion.DESCARTAR: Observacion.Estado.DESCARTADA,
    Decision.Accion.REABRIR: Observacion.Estado.PENDIENTE,
}


@transaction.atomic
def decidir(observacion_id, accion, quien, nota=""):
    observacion = Observacion.objects.select_for_update().get(pk=observacion_id)
    if accion not in ESTADO_TRAS:
        raise DecisionNoValida("Esa acción no existe.")
    if not quien:
        raise DecisionNoValida("Escribe tu nombre para guardar la decisión.")
    if accion == Decision.Accion.DESCARTAR and not nota:
        raise DecisionNoValida("Escribe por qué la descartas.")
    reabrir = accion == Decision.Accion.REABRIR
    if not (observacion.se_puede_reabrir if reabrir else observacion.pendiente):
        raise DecisionNoValida("La observación cambió. Revisa su estado actual.")
    corregida = observacion.estado == Observacion.Estado.CORREGIDA
    if corregida:
        _restaurar(observacion)
    observacion.estado = ESTADO_TRAS[accion]
    observacion.save(update_fields=["estado"])
    observacion.decisiones.create(accion=accion, quien=quien, nota=nota)
    if corregida:
        revisar(observacion.expediente_id)


GUARDADOS = ["valor", "pagina", "texto_origen", "comprobado", "motivo", "corregido_por"]


def _restaurar(observacion):
    """Deja el dato como estaba antes de la última corrección."""
    cambio = observacion.decisiones.filter(accion=Decision.Accion.CORREGIR).last().cambio
    dato = cambio and DatoExtraido.objects.filter(**cambio["dato"]).first()
    if not dato or dato.valor != cambio["despues"]:
        raise DecisionNoValida("El dato volvió a cambiar, así que ya no se puede deshacer.")
    if cambio["antes"] is None:
        dato.delete()
        return
    for nombre, valor in cambio["antes"].items():
        setattr(dato, nombre, valor)
    dato.save()


@transaction.atomic
def corregir(observacion_id, origen, valor, quien):
    """Cambia un dato de la observación, lo anota y vuelve a revisar."""
    observacion = Observacion.objects.select_for_update().get(pk=observacion_id)
    if not quien:
        raise DecisionNoValida("Escribe tu nombre para guardar la corrección.")
    if not observacion.pendiente or origen not in observacion.origenes:
        raise DecisionNoValida("La observación cambió. Revisa su estado actual.")
    documento = Documento.objects.select_related("expediente__tipo").get(pk=origen["documento"])
    campo = next(c for c in documento.definicion["campos"] if c["clave"] == origen["campo"])
    valor = validar(campo["formato"], valor)

    dato = documento.datos.filter(campo=campo["clave"]).first()
    anterior = como(dato.valor, campo["formato"]) if dato else "sin dato"
    if dato and dato.valor == valor and dato.comprobado:
        raise DecisionNoValida("Ese valor es el mismo que ya estaba.")
    antes = {n: getattr(dato, n) for n in GUARDADOS} if dato else None
    dato = dato or DatoExtraido(documento=documento, campo=campo["clave"], pagina=1)
    dato.valor, dato.corregido_por, dato.comprobado, dato.motivo = valor, quien, True, ""
    dato.save()

    observacion.estado = Observacion.Estado.CORREGIDA
    observacion.save(update_fields=["estado"])
    nota = (
        f"{campo['nombre']} en {documento.nombre_tipo}: "
        f"{anterior} → {como(valor, campo['formato'])}"
    )
    cambio = {
        "dato": {"documento_id": documento.pk, "campo": campo["clave"]},
        "antes": antes,
        "despues": valor,
    }
    observacion.decisiones.create(
        accion=Decision.Accion.CORREGIR, quien=quien, nota=nota, cambio=cambio
    )
    if revisar(documento.expediente_id):
        observacion.refresh_from_db()
        if observacion.vigente:  # se cancela todo: no queda como corregida
            raise DecisionNoValida("Con ese valor el problema sigue igual.")


def validar(formato, valor):
    valor = " ".join(valor.split())
    if not valor:
        raise DecisionNoValida("Escribe el valor correcto.")
    if formato == "dinero":
        hallados = importes(valor)
        if len(hallados) != 1 or not re.fullmatch(r"\$?\s?[\d,]+(\.\d+)?", valor):
            raise DecisionNoValida("Escribe una cantidad, como 1,234.50.")
        return str(hallados.pop())
    if formato == "fecha":
        try:
            return date.fromisoformat(valor).isoformat()
        except ValueError as e:
            raise DecisionNoValida("Escribe una fecha válida.") from e
    if formato == "rfc":
        valor = valor.upper()
        if not RFC.fullmatch(valor):
            raise DecisionNoValida("Eso no tiene la forma de un RFC.")
    return valor
