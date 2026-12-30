import logging
import time

from celery import shared_task
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db import DatabaseError, transaction

from ia import ErrorIA, ErrorTemporal, obtener_motor

from .comprobacion import comprobar, copiar_del_documento
from .lectura import PdfNoLegible, leer_paginas
from .models import DatoExtraido, Documento, Fragmento, LlamadaIA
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
    llamada = LlamadaIA(documento=documento, motivo="extraer", modelo=motor.modelo)
    inicio = time.monotonic()
    try:
        respuesta = motor.leer(paginas, documento.expediente.tipo.definicion)
        llamada.tokens_entrada = respuesta.tokens_entrada
        llamada.tokens_salida = respuesta.tokens_salida
        llamada.costo_estimado = respuesta.costo_estimado
        return respuesta.lectura, motor
    except Exception as e:
        llamada.error = f"{type(e).__name__}: {e}"[:300]
        raise
    finally:
        llamada.duracion_ms = int((time.monotonic() - inicio) * 1000)
        llamada.save()


@transaction.atomic
def _guardar(documento, paginas, lectura, motor):
    documento.fragmentos.all().delete()
    documento.datos.all().delete()
    Fragmento.objects.bulk_create(
        Fragmento(documento=documento, pagina=n, texto=t) for n, t in enumerate(paginas, 1)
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
