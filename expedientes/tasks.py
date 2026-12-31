import logging

from celery import shared_task
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db import DatabaseError, transaction

from ia import ErrorIA, ErrorTemporal, obtener_motor

from .agente import responder
from .busqueda import indexar
from .comprobacion import comprobar, copiar_del_documento, sin_acentos
from .cuentas import borrar_invitados_vencidos
from .lectura import PdfNoLegible, leer_paginas
from .models import DatoExtraido, Documento, Fragmento, Pregunta
from .registro import registrar
from .revision import revisar

log = logging.getLogger(__name__)
ESPERAS = [5, 20, 60, 120]


@shared_task(bind=True, max_retries=len(ESPERAS))
def procesar_documento(self, documento_id):
    """Lee, clasifica, extrae y comprueba. Repetirla no duplica datos."""
    documentos = Documento.objects.filter(pk=documento_id)
    documento = documentos.select_related("expediente__tipo").first()
    if not documento or documento.estado == Documento.Estado.LISTO:
        return
    try:
        _procesar(self, documento)
    except (DatabaseError, ObjectDoesNotExist):
        if documentos.exists():
            raise
        log.info("documento %s: lo eliminaron durante la lectura", documento_id)


def _procesar(tarea, documento):
    documento.marcar(Documento.Estado.LEYENDO)
    log.info("documento %s: inicia", documento.pk)
    try:
        with documento.archivo.open("rb") as archivo:
            paginas = leer_paginas(archivo.read(), settings.MAX_PAGINAS_POR_PDF)
        lectura, motor = _consultar(documento, paginas)
        _guardar(documento, paginas, lectura, motor)
    except ErrorTemporal as e:
        if tarea.request.retries < tarea.max_retries:
            documento.marcar(Documento.Estado.PENDIENTE)
            raise tarea.retry(exc=e, countdown=ESPERAS[tarea.request.retries]) from e
        documento.marcar(
            Documento.Estado.ERROR, "El servicio de IA no respondió. Intenta más tarde."
        )
    except (PdfNoLegible, ErrorIA) as e:
        documento.marcar(Documento.Estado.ERROR, str(e))
    except Exception:
        documento.marcar(Documento.Estado.ERROR, "Ocurrió un error inesperado al leerlo.")
        raise
    revisar(documento.expediente_id)
    log.info("documento %s: %s", documento.pk, documento.estado)


def _consultar(documento, paginas):
    motor = obtener_motor()
    with registrar("extraer", motor.modelo, documento=documento) as anotar:
        respuesta = anotar(motor.leer(paginas, documento.expediente.tipo.definicion))
    return respuesta.lectura, motor


@transaction.atomic
def _guardar(documento, paginas, lectura, motor):
    documento.fragmentos.all().delete()
    documento.datos.all().delete()
    Fragmento.objects.bulk_create(
        Fragmento(documento=documento, pagina=n, texto=t, simple=sin_acentos(t))
        for n, t in enumerate(paginas, 1)
    )

    definicion = documento.expediente.tipo.documento(lectura.tipo)
    documento.tipo = lectura.tipo if definicion else ""
    leidos = {c.campo: c for c in lectura.campos} if definicion else {}
    datos = []
    # Se recorre la definición, no la respuesta: un campo que no se pidió nunca se guarda.
    for campo in definicion["campos"] if definicion else []:
        leido = leidos.get(campo["clave"])
        if not leido or not leido.valor.strip():
            continue
        existe = 1 <= leido.pagina <= len(paginas)
        valor = leido.valor.strip()
        if campo["formato"] == "texto":
            valor = copiar_del_documento(valor, leido.texto_origen)
        motivo = comprobar(
            campo["formato"],
            valor,
            leido.texto_origen,
            paginas[leido.pagina - 1] if existe else None,
        )
        datos.append(
            DatoExtraido(
                documento=documento,
                campo=campo["clave"],
                valor=valor,
                pagina=leido.pagina if existe else 1,
                texto_origen=leido.texto_origen,
                comprobado=not motivo,
                motivo=motivo,
            )
        )
    DatoExtraido.objects.bulk_create(datos)
    documento.paginas = len(paginas)
    documento.motor = motor.modelo
    documento.estado = Documento.Estado.LISTO
    documento.error = ""
    documento.save()
    transaction.on_commit(lambda: indexar_documento.delay(documento.pk))


@shared_task(bind=True, max_retries=len(ESPERAS))
def indexar_documento(self, documento_id):
    """Aparte de la lectura: si falla, el documento sirve y se encuentra por palabras."""
    documento = Documento.objects.select_related("expediente__tipo").filter(pk=documento_id).first()
    if not documento:
        return
    try:
        indexar(documento)
    except ErrorTemporal as e:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=e, countdown=ESPERAS[self.request.retries]) from e
        log.warning("documento %s: sin vectores por ahora", documento_id)
    except ErrorIA as e:
        log.warning("documento %s: sin vectores (%s)", documento_id, e)


ESPERAS_PREGUNTA = [4, 15, 45]  # juntas cubren un límite por minuto


@shared_task(bind=True, max_retries=len(ESPERAS_PREGUNTA))
def responder_pregunta(self, pregunta_id):
    preguntas = Pregunta.objects.select_related("expediente__tipo").filter(pk=pregunta_id)
    pregunta = preguntas.first()
    if not pregunta or pregunta.estado != Pregunta.Estado.PENSANDO:
        return
    pregunta.pasos = []
    try:
        pregunta.frases = responder(pregunta)
        pregunta.estado = Pregunta.Estado.LISTA
    except ErrorTemporal as e:
        if self.request.retries < self.max_retries:
            aviso = {
                "accion": "El servicio de IA está ocupado. Se intenta otra vez.",
                "paginas": [],
            }
            preguntas.update(pasos=[aviso])
            raise self.retry(exc=e, countdown=ESPERAS_PREGUNTA[self.request.retries]) from e
        pregunta.error = "El servicio de IA no respondió. Intenta en un minuto."
    except ErrorIA as e:
        pregunta.error = str(e)
    except Exception:
        if not preguntas.exists():
            return  # borraron la conversación mientras respondía
        log.exception("pregunta %s", pregunta_id)
        pregunta.error = "Ocurrió un error inesperado al responder."
    if pregunta.error:
        pregunta.estado = Pregunta.Estado.ERROR
    campos = ("estado", "frases", "error", "pasos", "propuesta")
    preguntas.update(**{c: getattr(pregunta, c) for c in campos})


@shared_task
def borrar_invitados():
    log.info("invitados borrados: %s", borrar_invitados_vencidos())
