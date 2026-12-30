from decimal import Decimal

import pytest
from celery.exceptions import Retry
from django.core.files.base import ContentFile

from expedientes import tasks
from expedientes.models import Documento, LlamadaIA
from ia import ErrorTemporal, Lectura, Respuesta

pytestmark = pytest.mark.django_db


class MotorFalso:
    modelo = "falso"

    def __init__(self, respuesta):
        self.respuesta = respuesta

    def leer(self, *_):
        if isinstance(self.respuesta, Exception):
            raise self.respuesta
        return Respuesta(
            Lectura(**self.respuesta),
            tokens_entrada=100,
            tokens_salida=20,
            costo_estimado=Decimal("0.00008"),
        )


@pytest.fixture
def factura(expediente, pdfs):
    return expediente.documentos.create(
        nombre="factura.pdf", archivo=ContentFile(pdfs["completo"]["factura.pdf"], "f.pdf")
    )


def usar(monkeypatch, respuesta):
    monkeypatch.setattr(tasks, "obtener_motor", lambda: MotorFalso(respuesta))


def test_guarda_datos_comprobados_y_paginas(factura):
    tasks.procesar_documento(factura.pk)
    factura.refresh_from_db()
    assert (factura.estado, factura.tipo, factura.motor) == ("listo", "factura", "simulado")
    assert factura.datos.count() == 7
    assert not factura.datos.filter(comprobado=False).exists()
    assert factura.fragmentos.count() == factura.paginas == 1


def test_repetir_no_duplica(factura):
    tasks.procesar_documento(factura.pk)
    factura.marcar(Documento.Estado.PENDIENTE)
    tasks.procesar_documento(factura.pk)
    assert factura.datos.count() == 7


def test_cita_falsa_y_campo_inventado(factura, monkeypatch):
    campos = [
        {"campo": "total", "valor": "1.00", "pagina": 1, "texto_origen": "Total: $1.00"},
        {"campo": "folio", "valor": "F-1361", "pagina": 9, "texto_origen": "Folio: F-1361"},
        {"campo": "aprobado", "valor": "sí", "pagina": 1, "texto_origen": "Factura"},
    ]
    usar(monkeypatch, {"tipo": "factura", "campos": campos})
    tasks.procesar_documento(factura.pk)
    assert set(factura.datos.values_list("campo", "comprobado")) == {
        ("total", False),
        ("folio", False),
    }


def test_tipo_desconocido_no_guarda_datos(factura, monkeypatch):
    campos = [{"campo": "total", "valor": "1", "pagina": 1, "texto_origen": "1"}]
    usar(monkeypatch, {"tipo": "receta", "campos": campos})
    tasks.procesar_documento(factura.pk)
    factura.refresh_from_db()
    assert (factura.estado, factura.tipo, factura.datos.count()) == ("listo", "", 0)


def test_registra_consumo_y_error(factura, monkeypatch):
    usar(monkeypatch, {"tipo": "factura", "campos": []})
    tasks.procesar_documento(factura.pk)
    assert LlamadaIA.objects.get().tokens_entrada == 100

    factura.marcar(Documento.Estado.PENDIENTE)
    usar(monkeypatch, ErrorTemporal("429"))
    with pytest.raises((Retry, ErrorTemporal)):
        tasks.procesar_documento(factura.pk)
    assert "429" in LlamadaIA.objects.first().error


@pytest.mark.parametrize("contenido", [b"%PDF-1.7 roto", b""])
def test_pdf_ilegible_explica_el_motivo(expediente, contenido):
    d = expediente.documentos.create(nombre="x.pdf", archivo=ContentFile(contenido, "x.pdf"))
    tasks.procesar_documento(d.pk)
    d.refresh_from_db()
    assert d.estado == "error"
    assert "dañado" in d.error
