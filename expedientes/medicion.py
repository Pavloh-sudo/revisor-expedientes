"""Mide el sistema completo contra respuestas conocidas. Califica el código, no otro modelo."""

import secrets
import time
from datetime import date, timedelta
from decimal import Decimal

from django.core.files.base import ContentFile
from django.db.models import Count, Q, Sum
from django.utils import timezone

from ejemplos.generador import MEDICION, esperado, generar
from ejemplos.preguntas import CASOS
from ia import obtener_motor

from .comprobacion import fechas, importes, sin_acentos
from .cuentas import borrar_cuenta
from .models import (
    Cuenta,
    Documento,
    Expediente,
    LlamadaIA,
    Medicion,
    Observacion,
    Pregunta,
    TipoExpediente,
)
from .tasks import procesar_documento, responder_pregunta
from .templatetags.formato import como

PREFIJO = "medicion-"
PACIENCIA = 6 * 60  # segundos que se espera a un expediente o a una pregunta


# --- Calificar ------------------------------------------------------------


def _igual(formato, uno, otro):
    if formato == "dinero":
        try:
            return Decimal(uno) == Decimal(otro)
        except ArithmeticError:
            return False
    return " ".join(sin_acentos(uno).split()) == " ".join(sin_acentos(otro).split())


def calificar_lectura(expediente, ejemplo):
    """Compara cada dato con el esperado y cada observación con los errores sembrados."""
    documentos = {d.nombre: d for d in expediente.documentos.prefetch_related("datos")}
    fallas, datos, correctos, sin_aviso, tipos = [], 0, 0, 0, 0
    for tipo, campos in esperado(ejemplo).items():
        documento = documentos[f"{tipo.replace('_', '-')}.pdf"]
        definicion = expediente.tipo.documento(tipo)
        tipos += documento.tipo == tipo
        leidos = {d.campo: d for d in documento.datos.all()} if documento.tipo == tipo else {}
        for campo in definicion["campos"]:
            valor = campos.get(campo["clave"], (None,))[0]
            dato = leidos.get(campo["clave"])
            if valor is None and dato is None:
                continue  # no venía y no se inventó
            datos += 1
            if valor is not None and dato and _igual(campo["formato"], valor, dato.valor):
                correctos += 1
                continue
            # Lo que falta y lo dudoso aparece como observación; lo demás pasa como bueno.
            callado = bool(dato and dato.comprobado)
            sin_aviso += callado
            fallas.append(
                {
                    "que": f"{definicion['nombre']}, {campo['nombre']}",
                    "esperaba": como(valor, campo["formato"]) if valor else "que no estuviera",
                    "obtuvo": como(dato.valor, campo["formato"]) if dato else "nada",
                    "sin_aviso": callado,
                }
            )
    halladas = {o.regla: o.titulo for o in expediente.observaciones.filter(vigente=True)}
    return {
        "documentos": len(documentos),
        "tipos": tipos,
        "datos": datos,
        "correctos": correctos,
        "sin_aviso": sin_aviso,
        "errores": len(ejemplo.errores),
        "detectados": len(ejemplo.errores.keys() & halladas.keys()),
        "no_detectados": [t for r, t in ejemplo.errores.items() if r not in halladas],
        "falsas": [t for r, t in halladas.items() if r not in ejemplo.errores],
        "fallas": fallas,
    }


def _dice(texto, valor):
    if isinstance(valor, date):
        return valor in fechas(texto)
    if isinstance(valor, Decimal):
        return valor in importes(texto)
    return any(sin_acentos(parte) in sin_acentos(texto) for parte in valor.split("|"))


def _citado(cita):
    """La cita guardada, escrita como en los casos."""
    if cita["tipo"] == "pagina":
        return Documento.objects.get(pk=cita["documento"]).tipo, cita["pagina"]
    if cita["tipo"] == "observacion":
        return Observacion.objects.get(pk=cita["observacion"]).regla
    return cita["tipo"]


def calificar_respuesta(pregunta, caso):
    texto = " ".join(f["texto"] for f in pregunta.frases)
    contesto = pregunta.estado == Pregunta.Estado.LISTA
    if not caso.esta and contesto and not pregunta.frases:
        return {"correcta": True, "cita": None}  # no hay nada que citar
    dijo = contesto and bool(caso.dice) and all(_dice(texto, v) for v in caso.dice)
    citas = {_citado(c) for f in pregunta.frases for c in f["citas"]}
    if not dijo or not caso.cita:
        return {"correcta": dijo, "cita": None}
    return {"correcta": True, "cita": bool(citas & set(caso.cita))}


# --- Correr ---------------------------------------------------------------


def _consumo(llamadas):
    suma = llamadas.aggregate(
        costo=Sum("costo_estimado"),
        ms=Sum("duracion_ms"),
        veces=Count("pk"),
        repetidas=Count("pk", filter=~Q(error="")),
    )
    return {
        "costo": float(suma["costo"] or 0),
        "segundos": round((suma["ms"] or 0) / 1000, 1),
        "llamadas": suma["veces"],
        "con_error": suma["repetidas"],
    }


class Medidor:
    def __init__(self, formato="", por_minuto=14, avisar=print):
        self.ejemplos = {c: e for c, e in MEDICION.items() if formato in ("", e.formato)}
        self.casos = [c for c in CASOS if (c.expediente or "") in {"", *self.ejemplos}]
        if formato:
            self.casos = [c for c in self.casos if c.expediente]
        self.por_minuto = por_minuto
        self.avisar = avisar
        self.expedientes = {}

    def correr(self):
        _limpiar()
        self.medicion = Medicion.objects.create(
            modelo=obtener_motor().modelo,
            por_leer=len(self.ejemplos),
            por_preguntar=len(self.casos),
        )
        self.cuenta = Cuenta.objects.create_user(PREFIJO + secrets.token_hex(4))
        try:
            for clave, ejemplo in self.ejemplos.items():
                self._leer(clave, ejemplo)
            self._esperar(self._todo_indexado, 90)
            for caso in self.casos:
                self._preguntar(caso)
            self.medicion.terminada = timezone.now()
            self.medicion.save()
        finally:
            borrar_cuenta(self.cuenta)
        return self.medicion

    def _leer(self, clave, ejemplo):
        archivos = generar(ejemplo)
        self._hacer_lugar(len(archivos))
        tipo = TipoExpediente.objects.get(clave="alta-proveedor")
        expediente = Expediente.objects.create(dueno=self.cuenta, nombre=ejemplo.nombre, tipo=tipo)
        # Se crean todos antes de leer el primero: la revisión espera al último.
        documentos = [
            expediente.documentos.create(archivo=ContentFile(pdf, name=nombre), nombre=nombre)
            for nombre, pdf in archivos.items()
        ]
        for documento in documentos:
            procesar_documento.delay(documento.pk)
        self._esperar(
            lambda: not expediente.documentos.filter(estado__in=["pendiente", "leyendo"]).exists()
        )
        self.expedientes[clave] = expediente
        renglon = {
            "expediente": ejemplo.nombre,
            "formato": ejemplo.formato,
            **calificar_lectura(expediente, ejemplo),
            **_consumo(LlamadaIA.objects.filter(documento__expediente=expediente)),
        }
        self._anotar("lecturas", renglon)
        self.avisar(
            f"{ejemplo.nombre}: {renglon['correctos']} de {renglon['datos']} datos, "
            f"{renglon['detectados']} de {renglon['errores']} errores, "
            f"{len(renglon['falsas'])} falsas alarmas"
        )

    def _preguntar(self, caso):
        self._hacer_lugar(4)
        pregunta = Pregunta.objects.create(
            dueno=self.cuenta, expediente=self.expedientes.get(caso.expediente), texto=caso.texto
        )
        responder_pregunta.delay(pregunta.pk)

        def lista():
            pregunta.refresh_from_db()
            return pregunta.estado != Pregunta.Estado.PENSANDO

        self._esperar(lista)
        renglon = {
            "expediente": pregunta.expediente.nombre if pregunta.expediente else "Todos",
            "formato": MEDICION[caso.expediente].formato if caso.expediente else "todos",
            "pregunta": caso.texto,
            "esta": caso.esta,
            "respuesta": " ".join(f["texto"] for f in pregunta.frases),
            "error": pregunta.error,
            **calificar_respuesta(pregunta, caso),
            **_consumo(pregunta.llamadas),
        }
        self._anotar("respuestas", renglon)
        # Las siguientes no deben ver esta respuesta como conversación anterior.
        pregunta.delete()
        marca = "bien" if renglon["correcta"] else "MAL"
        cita = {True: "", False: ", cita MAL", None: ""}[renglon["cita"]]
        self.avisar(f"[{marca}{cita}] {caso.texto} -> {renglon['respuesta'] or 'No lo encontré'}")

    def _anotar(self, lista, renglon):
        getattr(self.medicion, lista).append(renglon)
        self.medicion.save()

    def _todo_indexado(self):
        documentos = Documento.objects.filter(expediente__dueno=self.cuenta, estado="listo")
        return not documentos.filter(fragmentos__vector=None).exists()

    def _esperar(self, listo, segundos=PACIENCIA):
        limite = time.monotonic() + segundos
        while not listo() and time.monotonic() < limite:
            time.sleep(0.5)

    def _hacer_lugar(self, cuantas):
        """El proveedor limita las llamadas por minuto: espera a que quepan las siguientes."""
        while self.por_minuto:
            hace_un_minuto = timezone.now() - timedelta(seconds=60)
            van = LlamadaIA.objects.filter(
                creada__gt=hace_un_minuto, motivo__in=["extraer", "preguntar"]
            ).count()
            if van + cuantas <= max(self.por_minuto, cuantas):
                return
            time.sleep(1)


def _limpiar():
    """Restos de una corrida que se cerró a la mitad."""
    for cuenta in Cuenta.objects.filter(username__startswith=PREFIJO):
        borrar_cuenta(cuenta)
    Medicion.objects.filter(terminada=None).delete()


# --- Resumir --------------------------------------------------------------


def _suma(renglones, campo):
    return sum(r[campo] for r in renglones)


def resumir(medicion, formato=""):
    """Totales de una medición; con `formato`, solo los de ese formato."""
    lecturas = [x for x in medicion.lecturas if formato in ("", x["formato"])]
    respuestas = [x for x in medicion.respuestas if formato in ("", x["formato"])]
    con_cita = [r for r in respuestas if r["cita"] is not None]
    sin_dato = [r for r in respuestas if not r["esta"]]
    return {
        "datos": (_suma(lecturas, "correctos"), _suma(lecturas, "datos")),
        "sin_aviso": _suma(lecturas, "sin_aviso"),
        "tipos": (_suma(lecturas, "tipos"), _suma(lecturas, "documentos")),
        "errores": (_suma(lecturas, "detectados"), _suma(lecturas, "errores")),
        "falsas": sum(len(x["falsas"]) for x in lecturas),
        "respuestas": (_suma(respuestas, "correcta"), len(respuestas)),
        "citas": (_suma(con_cita, "cita"), len(con_cita)),
        "no_estaban": (_suma(sin_dato, "correcta"), len(sin_dato)),
        "expediente": _promedio(lecturas),
        "pregunta": _promedio(respuestas),
    }


def _promedio(renglones):
    n = len(renglones) or 1
    return {
        "costo": _suma(renglones, "costo") / n,
        "segundos": _suma(renglones, "segundos") / n,
        "llamadas": _suma(renglones, "llamadas") / n,
    }
