import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from ejemplos.generador import EJEMPLOS
from expedientes.models import DatoExtraido, Documento, Expediente, TipoExpediente

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def tipo(transactional_db):
    # Las pruebas con transacciones reales vacían la base, incluido el tipo inicial.
    from expedientes.alta_proveedor import ALTA_PROVEEDOR

    TipoExpediente.objects.get_or_create(
        clave="alta-proveedor",
        defaults={"nombre": "Alta de proveedor", "definicion": ALTA_PROVEEDOR},
    )


def pdf(contenido, nombre="a.pdf"):
    return SimpleUploadedFile(nombre, contenido, "application/pdf")


def enviar(client, *archivos):
    datos = {"nombre": "Alta", "tipo": TipoExpediente.objects.get().pk, "archivos": archivos}
    return client.post(reverse("nuevo"), datos)


def test_lista_vacia_ofrece_ejemplos(client):
    r = client.get(reverse("lista"))
    assert EJEMPLOS["completo"].nombre in r.content.decode()


def test_lista_muestra_primero_el_mas_nuevo(client):
    for clave in ("completo", "completo-2"):
        client.post(reverse("crear_ejemplo", args=[clave]))
    nombres = [e.nombre for e in client.get(reverse("lista")).context["expedientes"]]
    assert nombres == [EJEMPLOS["completo-2"].nombre, EJEMPLOS["completo"].nombre]


def test_subir_varios(client, pdfs):
    archivos = [pdf(c, n) for n, c in pdfs["completo"].items()]
    r = enviar(client, *archivos)
    expediente = Expediente.objects.get()
    assert r.url == expediente.get_absolute_url()
    assert expediente.documentos.filter(estado="listo").count() == 6


def test_archivo_falso_no_guarda_nada(client, pdfs):
    r = enviar(client, pdf(pdfs["completo"]["factura.pdf"]), pdf(b"MZ programa", "malo.pdf"))
    assert r.status_code == 422
    assert "malo.pdf no es un PDF" in r.content.decode()
    assert not Expediente.objects.exists()


def test_archivo_grande(client, settings):
    settings.MAX_MB_POR_PDF = 0
    assert "pesa más de" in enviar(client, pdf(b"%PDF-1.7")).content.decode()


@pytest.mark.parametrize("clave", EJEMPLOS)
def test_ejemplo_completo(client, clave):
    r = client.post(reverse("crear_ejemplo", args=[clave]), follow=True)
    assert r.status_code == 200
    assert Documento.objects.exclude(estado="listo").count() == 0
    assert not DatoExtraido.objects.filter(comprobado=False).exists()


def test_elegir_dato_muestra_su_pagina_resaltada(client):
    client.post(reverse("crear_ejemplo", args=["completo"]))
    dato = DatoExtraido.objects.get(campo="monto")
    url = Expediente.objects.get().get_absolute_url()
    r = client.get(url, {"doc": dato.documento_id, "dato": dato.pk}, headers={"HX-Request": "true"})
    assert r.context["pagina"] == 3
    assert "HX-Request" in r["Vary"]
    assert r.context["hoja"]["cajas"]
    assert "<html" not in r.content.decode()
    imagen = client.get(reverse("pagina", args=[dato.documento_id, 3]))
    assert imagen.content.startswith(b"\x89PNG")
    assert client.get(reverse("pagina", args=[dato.documento_id, 99])).status_code == 404


@pytest.mark.parametrize("consulta", ["doc=x", "doc=999&dato=-1", "pagina=abc", "pagina=999"])
def test_parametros_raros_no_rompen(client, consulta):
    client.post(reverse("crear_ejemplo", args=["completo"]))
    assert (
        client.get(f"{Expediente.objects.get().get_absolute_url()}?{consulta}").status_code == 200
    )


def test_nombre_de_archivo_se_escapa(client):
    enviar(client, pdf(b"%PDF-1.7 roto", "<img src=x onerror=alert(1)>.pdf"))
    html = client.get(Expediente.objects.get().get_absolute_url()).content.decode()
    assert "<img src=x" not in html
    assert "Volver a intentar" in html
