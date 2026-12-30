import re

import pytest
from django.urls import reverse
from django.utils import timezone

from expedientes.models import Documento, Expediente, Pregunta

pytestmark = pytest.mark.django_db
HTMX = {"HTTP_HX_REQUEST": "true"}


@pytest.fixture
def expediente_leido(client, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        client.post("/expedientes/ejemplo/total-distinto/")
    return Expediente.objects.get()


@pytest.fixture
def direccion(expediente_leido):
    return reverse("preguntar", args=[expediente_leido.pk])


def texto(r):
    return r.content.decode()


def test_sin_preguntas_da_sugerencias_y_muestra_las_paginas(client, direccion):
    r = texto(client.get(direccion))
    assert "¿Cuándo termina el contrato?" in r
    assert r.count('class="papel"') == 8


def test_preguntar_responde_con_la_cita_abierta(
    client, direccion, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        r = client.post(direccion, {"texto": "¿Cuándo termina el contrato?"})
    assert r.url == direccion
    r = texto(client.get(direccion))
    assert "Contrato, p. 2" in r
    assert "Resaltado: El contrato termina el 15 de octubre de 2027." in r
    assert 'aria-current="true"' in r
    clave = re.search(r"cita=([\d.]+)", r)[1]
    assert "Resaltado" in texto(client.get(f"{direccion}?cita={clave}", **HTMX))


def test_mientras_piensa_ilumina_paginas_y_solo_cambia_si_hay_algo_nuevo(
    client, direccion, expediente_leido
):
    contrato = expediente_leido.documentos.get(tipo="contrato")
    p = Pregunta.objects.create(
        expediente=expediente_leido,
        texto="¿Cuándo?",
        pasos=[{"accion": "Buscó «fin»", "paginas": [[contrato.pk, 2]]}],
    )
    r = texto(client.get(direccion))
    assert r.count("<li style") == 8
    assert len(re.findall(r"<li style=\S+ data-ahora", r)) == 1
    vista = re.search(r"vista=([\w.-]+)", r)[1]
    assert client.get(f"{direccion}?vista={vista}", **HTMX).status_code == 204
    Pregunta.objects.filter(pk=p.pk).update(estado="lista")
    r = client.get(f"{direccion}?vista={vista}", **HTMX)
    assert r["HX-Reswap"] == "outerHTML transition:true"
    assert "No lo encontré" in texto(r)
    assert "hx-trigger" not in texto(r)


def test_pregunta_vacia_no_se_guarda(client, direccion):
    client.post(direccion, {"texto": "   "})
    assert not Pregunta.objects.exists()


def test_detenida_ofrece_preguntar_otra_vez(client, direccion, expediente_leido):
    p = Pregunta.objects.create(expediente=expediente_leido, texto="¿Cuándo?")
    hace = timezone.now() - timezone.timedelta(minutes=4)
    Pregunta.objects.filter(pk=p.pk).update(actualizada=hace)
    r = texto(client.get(direccion))
    assert "Preguntar otra vez" in r
    assert "hx-trigger" not in r


def test_cita_de_un_documento_quitado(client, direccion, expediente_leido):
    factura = expediente_leido.documentos.get(tipo="factura")
    cita = {"tipo": "pagina", "documento": factura.pk, "pagina": 1, "nombre": "Factura, p. 1"}
    frases = [{"texto": "Total.", "citas": [cita | {"texto": "Total"}]}]
    Pregunta.objects.create(expediente=expediente_leido, texto="¿?", estado="lista", frases=frases)
    Documento.objects.filter(pk=factura.pk).delete()
    assert "ya no está" in texto(client.get(direccion))


def test_el_texto_no_se_interpreta_como_html(client, direccion, expediente_leido):
    Pregunta.objects.create(expediente=expediente_leido, texto="<script>x</script>", estado="lista")
    assert "<script>x" not in texto(client.get(direccion))


def test_sobre_todos_y_borrar(client, expediente_leido, django_capture_on_commit_callbacks):
    todos = reverse("preguntar_a_todos")
    with django_capture_on_commit_callbacks(execute=True):
        client.post(todos, {"texto": "¿Qué no coincide?"})
    r = texto(client.get(todos))
    assert "Total: no coincide" in r
    assert "?obs=" in r
    propia = Pregunta.objects.create(expediente=expediente_leido, texto="otra")
    client.post(reverse("borrar_charla_de_todos"))
    assert list(Pregunta.objects.all()) == [propia]
