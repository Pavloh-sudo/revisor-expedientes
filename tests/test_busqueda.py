import pytest

from expedientes.busqueda import buscar, indexar
from expedientes.models import Documento, Expediente, Fragmento, LlamadaIA
from expedientes.tasks import procesar_documento
from ia import ErrorTemporal
from ia.simulado import MotorSimulado

pytestmark = pytest.mark.django_db


@pytest.fixture
def expedientes(client, django_capture_on_commit_callbacks):
    for clave in ("completo", "total-distinto"):
        with django_capture_on_commit_callbacks(execute=True):
            client.post(f"/expedientes/ejemplo/{clave}/")
    return {e.nombre.split()[0]: e for e in Expediente.objects.all()}


def test_cada_pagina_queda_con_vector_y_palabras(expedientes):
    assert Fragmento.objects.count() == 16
    assert not Fragmento.objects.filter(vector=None).exists()
    assert LlamadaIA.objects.filter(motivo="indexar").count() == 12


@pytest.mark.parametrize(
    ("texto", "tipo", "pagina"),
    [
        ("SCA180312QX4 régimen", "constancia_fiscal", 1),
        ("cuando TERMINA el contrato", "contrato", 2),
        ("cotizacion valida hasta", "cotizacion", 1),
    ],
)
def test_encuentra_la_pagina(expedientes, texto, tipo, pagina):
    primera = buscar(texto, [expedientes["Suministros"]])[0]
    assert (primera.documento.tipo, primera.pagina) == (tipo, pagina)


def test_solo_busca_en_su_expediente(expedientes):
    halladas = buscar("contrato factura total", [expedientes["Rótulos"]], limite=20)
    assert {f.documento.expediente_id for f in halladas} == {expedientes["Rótulos"].pk}
    assert (
        len(
            {f.documento.expediente_id for f in buscar("contrato", expedientes.values(), limite=20)}
        )
        == 2
    )


@pytest.mark.parametrize("texto", ["", "¿?", "' or 1=1 --", '"', "a & | !"])
def test_textos_raros_no_rompen(expedientes, texto):
    buscar(texto, expedientes.values())


def test_sin_vectores_quedan_las_palabras(expedientes, monkeypatch):
    def falla(*_):
        raise ErrorTemporal("429")

    monkeypatch.setattr(MotorSimulado, "vectorizar_consulta", falla)
    assert buscar("RFB150824LM7", [expedientes["Rótulos"]])[0].documento.tipo in (
        "contrato",
        "factura",
        "constancia_fiscal",
    )


def test_indexar_no_repite_lo_hecho(expedientes):
    antes = LlamadaIA.objects.count()
    indexar(Documento.objects.first())
    assert LlamadaIA.objects.count() == antes


def test_si_no_hay_vectores_la_lectura_no_falla(expediente, pdfs, monkeypatch, settings):
    from django.core.files.base import ContentFile

    monkeypatch.setattr("expedientes.tasks.indexar_documento.delay", lambda pk: None)
    archivo = ContentFile(pdfs["completo"]["factura.pdf"], "f.pdf")
    documento = expediente.documentos.create(nombre="factura.pdf", archivo=archivo)
    procesar_documento(documento.pk)
    assert buscar("factura", [expediente])[0].documento == documento
