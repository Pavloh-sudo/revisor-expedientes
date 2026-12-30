"""Nadie ve lo ajeno, ni por la pantalla ni preguntándole al agente."""

from datetime import timedelta

import pytest
from django.test import Client
from django.urls import get_resolver, reverse
from django.utils import timezone

from expedientes.cuentas import MAX_FALLOS, borrar_invitados_vencidos
from expedientes.herramientas import Herramientas
from expedientes.models import Cuenta, Documento, Expediente, LlamadaIA, Observacion, Pregunta

pytestmark = pytest.mark.django_db
PUBLICAS = {"entrar", "probar", "entrar_local", "salud"}


@pytest.fixture
def ajeno(client, django_capture_on_commit_callbacks):
    """Un expediente de Ana."""
    with django_capture_on_commit_callbacks(execute=True):
        client.post(reverse("crear_ejemplo", args=["total-distinto"]))
    return Expediente.objects.get()


@pytest.fixture
def otra():
    navegador = Client()
    navegador.force_login(Cuenta.objects.create_user("beto"))
    return navegador


def direccion(ruta, pk=1):
    valores = {"pk": pk, "numero": 1, "clave": "completo"}
    pide = {nombre: valores[nombre] for nombre in ruta.pattern.converters}
    return reverse(ruta.name, kwargs=pide)


@pytest.mark.parametrize("ruta", get_resolver().url_patterns[0].url_patterns, ids=lambda r: r.name)
def test_toda_pantalla_pide_sesion(ruta, db):
    r = Client().get(direccion(ruta))
    if ruta.name in PUBLICAS:
        assert r.status_code in (200, 405)
    else:
        assert r.status_code == 302 and r.url.startswith("/entrar/")


def test_lo_ajeno_no_existe_en_ninguna_ruta(ajeno, otra):
    documento = ajeno.documentos.first()
    pks = {
        "quitar": documento.pk,
        "pagina": documento.pk,
        "reintentar": documento.pk,
        "decidir": Observacion.objects.get().pk,
        "corregir": Observacion.objects.get().pk,
    }
    antes = (Documento.objects.count(), Observacion.objects.get().estado)
    probadas = 0
    for ruta in get_resolver().url_patterns[0].url_patterns:
        if "pk" not in ruta.pattern.converters:
            continue
        url = direccion(ruta, pks.get(ruta.name, ajeno.pk))
        for r in (otra.get(url), otra.post(url, {"accion": "aceptar", "quien": "B", "texto": "x"})):
            assert r.status_code in (404, 405), (ruta.name, r.status_code)
            probadas += r.status_code == 404
    assert probadas >= 10
    assert (Documento.objects.count(), Observacion.objects.get().estado) == antes


def test_la_lista_y_la_mesa_solo_traen_lo_propio(ajeno, otra):
    assert otra.get(reverse("lista")).context["expedientes"] == []
    assert otra.get(reverse("preguntar_a_todos")).context["hojas"] == []


def test_el_agente_tampoco_ve_lo_ajeno(ajeno, otra):
    beto = Cuenta.objects.get(username="beto")
    pregunta = Pregunta.objects.create(dueno=beto, texto="¿Qué contratos hay?")
    h = Herramientas(pregunta, lambda *_: None)
    assert h.usar("listar_expedientes", {}) == []
    assert h.usar("listar_observaciones", {}) == []
    assert h.usar("buscar_en_documentos", {"texto": "contrato"}) == []
    with pytest.raises(Exception, match="no existe"):
        h.usar("ver_datos", {"expediente": ajeno.pk})


def test_htmx_sin_sesion_recarga_la_pagina(db):
    r = Client().get(reverse("lista"), headers={"HX-Request": "true"})
    assert (r.status_code, r["HX-Refresh"]) == (204, "true")


def entrar(navegador, clave, usuario="ana"):
    return navegador.post(reverse("entrar"), {"username": usuario, "password": clave})


def test_entrar_y_pausa_tras_muchos_intentos(cuenta):
    cuenta.set_password("correcta-1234")
    cuenta.save()
    assert entrar(Client(), "correcta-1234").url == "/"
    for _ in range(MAX_FALLOS):
        assert "no coinciden" in entrar(Client(), "mala").content.decode()
    assert "Espera 15 minutos" in entrar(Client(), "correcta-1234").content.decode()


def test_no_redirige_a_otro_sitio(cuenta):
    cuenta.set_password("correcta-1234")
    cuenta.save()
    datos = {"username": "ana", "password": "correcta-1234", "next": "https://malo.example/"}
    assert Client().post(reverse("entrar"), datos).url == "/"


def test_la_entrada_local_no_existe_en_el_servidor(settings, db):
    settings.DEBUG = False
    assert Client().post(reverse("entrar_local")).status_code == 404
    settings.DEBUG = True
    assert Client().post(reverse("entrar_local")).url == "/"
    assert Cuenta.objects.get().username == "local"


@pytest.fixture
def invitado(db):
    navegador = Client()
    navegador.post(reverse("probar"))
    return navegador


def crear(navegador, captura):
    with captura(execute=True):
        return navegador.post(reverse("crear_ejemplo", args=["completo"]), follow=True)


def test_al_salir_el_invitado_no_deja_nada(invitado, django_capture_on_commit_callbacks):
    crear(invitado, django_capture_on_commit_callbacks)
    archivo = Documento.objects.first().archivo
    gasto = LlamadaIA.objects.count()
    with django_capture_on_commit_callbacks(execute=True):
        invitado.post(reverse("salir"))
    assert not Cuenta.objects.exists() and not Expediente.objects.exists()
    assert not archivo.storage.exists(archivo.name)
    assert LlamadaIA.objects.count() == gasto  # lo gastado sigue contando


def test_solo_se_borran_los_invitados_vencidos(cuenta, invitado):
    Cuenta.objects.update(date_joined=timezone.now() - timedelta(hours=25))
    nuevo = Cuenta.objects.create_user("invitado-nuevo", invitado=True)
    assert borrar_invitados_vencidos() == 1
    assert set(Cuenta.objects.all()) == {cuenta, nuevo}


def test_topes_del_invitado(invitado, settings, django_capture_on_commit_callbacks):
    settings.INVITADO_DOCUMENTOS = 6
    crear(invitado, django_capture_on_commit_callbacks)
    assert (
        "hasta 6 documentos" in crear(invitado, django_capture_on_commit_callbacks).content.decode()
    )
    assert Expediente.objects.count() == 1
    settings.INVITADO_LLAMADAS = 1
    invitado.post(reverse("preguntar_a_todos"), {"texto": "¿Qué falta?"})
    assert "Ya usaste todo" in Pregunta.objects.get().error


def test_muchas_pruebas_desde_la_misma_red(settings, db):
    settings.INVITADOS_POR_HORA = 2
    for _ in range(3):
        Client().post(reverse("probar"))
    assert Cuenta.objects.count() == 2


def test_el_invitado_confirma_que_son_inventados(invitado, pdfs):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from expedientes.models import TipoExpediente

    def subir(**extra):
        archivo = SimpleUploadedFile("f.pdf", pdfs["completo"]["factura.pdf"])
        datos = {"nombre": "Mío", "tipo": TipoExpediente.objects.get().pk, "archivos": archivo}
        return invitado.post(reverse("nuevo"), datos | extra)

    assert "Confirma que son documentos inventados" in subir().content.decode()
    assert subir(inventados="on").status_code == 302


def test_la_firma_es_la_de_la_cuenta(client, cuenta, ajeno):
    decidir = reverse("decidir", args=[Observacion.objects.get().pk])
    client.post(decidir, {"accion": "aceptar", "quien": "Ana Ruiz"})
    client.post(decidir, {"accion": "reabrir", "quien": "Otra Persona"})
    firmas = Observacion.objects.get().decisiones.values_list("quien", flat=True)
    assert list(firmas) == ["Ana Ruiz", "Ana Ruiz"]
