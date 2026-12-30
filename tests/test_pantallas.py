import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from ejemplos.generador import EJEMPLOS
from expedientes.models import (
    DatoExtraido,
    Documento,
    Expediente,
    Observacion,
    TipoExpediente,
)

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


@pytest.mark.parametrize(
    "consulta", ["doc=x", "doc=999&dato=-1", "doc=1&pagina=abc", "pagina=999", "obs=x&dato=9"]
)
def test_parametros_raros_no_rompen(client, consulta):
    client.post(reverse("crear_ejemplo", args=["completo"]))
    assert (
        client.get(f"{Expediente.objects.get().get_absolute_url()}?{consulta}").status_code == 200
    )


def test_nombre_de_archivo_se_escapa(client):
    enviar(client, pdf(b"%PDF-1.7 roto", "<img src=x onerror=alert(1)>.pdf"))
    url = f"{Expediente.objects.get().get_absolute_url()}?doc={Documento.objects.get().pk}"
    html = client.get(url).content.decode()
    assert "<img src=x" not in html
    assert "Volver a intentar" in html


def abrir(client, clave):
    client.post(reverse("crear_ejemplo", args=[clave]))
    return Expediente.objects.get().get_absolute_url()


def test_revision_sin_observaciones(client):
    assert "Todo coincide" in client.get(abrir(client, "completo")).content.decode()


def test_revision_muestra_la_pagina_de_cada_valor(client):
    url = abrir(client, "total-distinto")
    r = client.get(url)
    factura, cotizacion = [f["dato"] for f in r.context["elegida"].fuentes]
    assert r.context["dato"] == factura
    assert r.context["hoja"]["cajas"]
    otra = client.get(url, {"obs": r.context["elegida"].pk, "dato": cotizacion.pk})
    assert otra.context["visto"].tipo == "cotizacion"


def test_descartar_pide_motivo_y_recuerda_el_nombre(client):
    url = abrir(client, "total-distinto")
    decidir = reverse("decidir", args=[Observacion.objects.get().pk])
    r = client.post(decidir, {"accion": "descartar", "quien": "Pablo"}, follow=True)
    assert "Escribe por qué la descartas" in r.content.decode()
    assert Observacion.objects.get().pendiente

    client.post(decidir, {"accion": "descartar", "quien": "Pablo", "nota": "Se pactó maniobra"})
    html = client.get(url).content.decode()
    assert "Todo resuelto" in html
    assert "Se pactó maniobra" in html
    client.post(decidir, {"accion": "reabrir"})
    assert Observacion.objects.get().decisiones.last().quien == "Pablo"


def test_corregir_desde_la_pantalla(client):
    url = abrir(client, "rfc-distinto")
    rfc = Observacion.objects.get(regla="rfc:factura")
    datos = {**rfc.origenes[0], "valor": "SCA180312QX4", "quien": "Pablo"}
    client.post(reverse("corregir", args=[rfc.pk]), datos)
    r = client.get(url)
    assert len(r.context["pendientes"]) == 1
    assert "SCA180312QX9 → SCA180312QX4" in r.content.decode()


def test_lista_dice_cuantas_faltan(client):
    abrir(client, "incompleto")
    assert "2 por resolver" in client.get(reverse("lista")).content.decode()


def test_un_problema_confirmado_no_se_muestra_como_resuelto(client):
    url = abrir(client, "total-distinto")
    decidir = reverse("decidir", args=[Observacion.objects.get().pk])
    client.post(decidir, {"accion": "aceptar", "quien": "Pablo"})
    for pagina in (url, reverse("lista")):
        html = client.get(pagina).content.decode()
        assert "1 problema confirmado" in html
        assert "Nada pendiente" not in html


def test_deshacer_desde_el_aviso(client):
    abrir(client, "total-distinto")
    decidir = reverse("decidir", args=[Observacion.objects.get().pk])
    r = client.post(decidir, {"accion": "aceptar", "quien": "Pablo"}, follow=True)
    assert "Confirmaste el problema." in r.content.decode()
    assert "Deshacer" in r.content.decode()
    client.post(decidir, {"accion": "reabrir"})
    assert Observacion.objects.get().pendiente


def test_eliminar_borra_tambien_los_archivos(client, django_capture_on_commit_callbacks):
    abrir(client, "completo")
    archivos = [d.archivo for d in Documento.objects.all()]
    with django_capture_on_commit_callbacks(execute=True):
        r = client.post(reverse("eliminar", args=[Expediente.objects.get().pk]), follow=True)
    assert "Eliminaste" in r.content.decode()
    assert not Expediente.objects.exists()
    assert not any(a.storage.exists(a.name) for a in archivos)


def test_quitar_un_documento_revisa_otra_vez(client):
    abrir(client, "completo")
    client.post(reverse("quitar", args=[Documento.objects.get(tipo="factura").pk]))
    assert Observacion.objects.pendientes().get().titulo == "Falta: Factura"


def test_no_quita_el_unico_documento(client):
    abrir(client, "completo")
    unico = Documento.objects.first()
    Documento.objects.exclude(pk=unico.pk).delete()
    r = client.post(reverse("quitar", args=[unico.pk]), follow=True)
    assert "Es el único documento" in r.content.decode()
    assert Documento.objects.exists()


def test_eliminar_solo_por_post(client):
    abrir(client, "completo")
    assert client.get(reverse("eliminar", args=[Expediente.objects.get().pk])).status_code == 405


def test_filtra_y_busca_sin_acentos(client):
    for clave in ("completo", "total-distinto"):
        client.post(reverse("crear_ejemplo", args=[clave]))
    lista = reverse("lista")
    assert len(client.get(lista).context["expedientes"]) == 2
    assert [e.nombre for e in client.get(lista, {"ver": "resolver"}).context["expedientes"]] == [
        "Rótulos El Faro del Bajío"
    ]
    assert len(client.get(lista, {"q": "rotulos"}).context["expedientes"]) == 1
    vacia = client.get(lista, {"q": "nada de esto", "ver": "<b>"}).content.decode()
    assert "Ningún expediente coincide" in vacia
    assert "<b>" not in vacia


def test_marca_los_documentos_por_resolver(client):
    r = client.get(abrir(client, "total-distinto"))
    por_pk = {d.pk: d.tipo for d in r.context["documentos"]}
    assert {por_pk[pk] for pk in r.context["dudosos"]} == {"factura", "cotizacion"}


def test_mientras_lee_muestra_cada_hoja_y_al_final_hace_fundido(client):
    url = abrir(client, "completo")
    documento = Documento.objects.first()
    documento.marcar(Documento.Estado.LEYENDO)
    consulta = {"HX-Request": "true", "HX-Trigger": "trabajo"}
    r = client.get(url, headers=consulta)
    assert f'id="hoja-{documento.pk}-leyendo"' in r.content.decode()
    assert "HX-Reswap" not in r.headers
    documento.marcar(Documento.Estado.LISTO)
    r = client.get(url, headers=consulta)
    assert "hoja-" not in r.content.decode()
    assert r.headers["HX-Reswap"] == "outerHTML transition:true"


def test_miniatura_pesa_menos(client):
    abrir(client, "completo")
    pagina = reverse("pagina", args=[Documento.objects.first().pk, 1])
    assert len(client.get(f"{pagina}?chica").content) < len(client.get(pagina).content) / 2
