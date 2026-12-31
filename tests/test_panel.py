import io
import re
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from expedientes import reporte
from expedientes.herramientas import Herramientas
from expedientes.models import (
    Cuenta,
    DatoExtraido,
    Expediente,
    LlamadaIA,
    Medicion,
    Observacion,
    Pregunta,
)
from expedientes.revision import decidir

pytestmark = pytest.mark.django_db
HTMX = {"HX-Request": "true"}


@pytest.fixture
def dos(client, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        for clave in ("completo", "total-distinto"):
            client.post(reverse("crear_ejemplo", args=[clave]))
    return Expediente.objects.all()


def libro(r):
    return load_workbook(io.BytesIO(r.content))


def test_reporte_con_valores_de_excel(client, dos):
    decidir(Observacion.objects.get().pk, "aceptar", "Ana", "Hablar con ventas")
    hojas = libro(client.get(reverse("descargar_reporte")))
    assert hojas.sheetnames == ["Expedientes", "Observaciones", "Datos"]
    assert hojas["Expedientes"].max_row == 3
    observacion = [c.value for c in hojas["Observaciones"][2]]
    assert observacion[1] == "Total: no coincide"
    assert (observacion[4], observacion[5], observacion[7]) == (
        "Confirmada", "Ana", "Hablar con ventas",
    )  # fmt: skip
    valores = {(f[1].value, f[2].value): f[3] for f in hojas["Datos"].iter_rows(min_row=2)}
    assert isinstance(valores["Factura", "Total"].value, (int, float))
    assert valores["Contrato", "Fin de vigencia"].is_date


@pytest.mark.parametrize("texto", ["=1+1", '=HYPERLINK("http://x")', "+1", "-1", "@A1", "a\x07b"])
def test_un_texto_nunca_es_formula(client, dos, texto):
    DatoExtraido.objects.filter(campo="regimen").update(valor=texto)
    hoja = libro(client.get(reverse("descargar_reporte")))["Datos"]
    celdas = [f[3] for f in hoja.iter_rows(min_row=2) if f[2].value == "Régimen"]
    assert {c.data_type for c in celdas} == {"s"}
    assert celdas[0].value == texto.replace("\x07", "")


def test_reporte_por_grupo_y_solo_lo_propio(client, dos):
    otra = Cuenta.objects.create_user("beto")
    assert reporte.elegir(otra) == []
    ajeno = Expediente.objects.create(dueno=otra, nombre="Ajeno", tipo=dos[0].tipo)
    r = client.get(reverse("reporte"), {"ver": "resolver"})
    assert [e.nombre for e in r.context["reporte"]["expedientes"]] == ["Rótulos El Faro del Bajío"]
    descargar = reverse("descargar_reporte")
    assert client.get(descargar, {"expediente": ajeno.pk}).status_code == 404
    assert client.get(descargar, {"ver": "nada"}).status_code == 404
    assert libro(client.get(descargar, {"ver": "resolver"}))["Expedientes"].max_row == 2


@pytest.mark.parametrize("en_uno", [True, False])
def test_el_agente_propone_y_la_persona_descarga(
    client, cuenta, dos, en_uno, django_capture_on_commit_callbacks
):
    uno = dos.get(nombre="Suministros Ceiba Azul")
    url = reverse("preguntar", args=[uno.pk]) if en_uno else reverse("preguntar_a_todos")
    with django_capture_on_commit_callbacks(execute=True):
        client.post(url, {"texto": "Hazme un Excel"})
    assert Pregunta.objects.get().propuesta == ({"expediente": uno.pk} if en_uno else {"ver": ""})
    html = client.get(url).content.decode()
    assert "Descargar Excel" in html
    assert f"{1 if en_uno else 2} expediente{'' if en_uno else 's'} en Excel" in html


def test_al_llegar_al_limite_no_se_llama_al_modelo(client, cuenta, dos, settings):
    from expedientes.tasks import responder_pregunta

    LlamadaIA.objects.create(modelo="x", motivo="preguntar", costo_estimado=Decimal("0.5"))
    antes = LlamadaIA.objects.count()
    p = Pregunta.objects.create(dueno=cuenta, texto="¿Qué falta?")
    responder_pregunta.delay(p.pk)
    p.refresh_from_db()
    assert (p.estado, "Vuelve mañana" in p.error) == ("error", True)
    assert LlamadaIA.objects.count() == antes
    assert "Se llegó al límite" in client.get(reverse("consumo")).content.decode()
    LlamadaIA.objects.update(creada=timezone.now() - timezone.timedelta(days=1))
    responder_pregunta.delay(Pregunta.objects.create(dueno=cuenta, texto="¿Qué falta?").pk)
    assert LlamadaIA.objects.count() > antes


def test_consumo_solo_propio(client, cuenta):
    otra = Cuenta.objects.create_user("beto")
    for quien, costo in ((cuenta, "0.0100"), (otra, "0.2000")):
        LlamadaIA.objects.create(
            cuenta=quien, modelo="x", motivo="extraer", costo_estimado=Decimal(costo), error="503"
        )
    r = client.get(reverse("consumo"))
    assert r.context["total"] == Decimal("0.01")
    assert r.context["dias"][-1]["veces"] == 1
    assert len(r.context["errores"]) == 1
    assert r.context["gastado"] == Decimal("0.21")


LECTURA = {
    "expediente": "Uno", "formato": "conocido", "documentos": 1, "tipos": 1, "datos": 3,
    "correctos": 2, "sin_aviso": 1, "errores": 1, "detectados": 0, "no_detectados": ["RFC"],
    "falsas": ["Total"], "costo": 0.01, "segundos": 2.0, "llamadas": 1, "con_error": 0,
    "fallas": [{"que": "Folio", "esperaba": "A", "obtuvo": "<b>", "sin_aviso": True}],
}  # fmt: skip
RESPUESTA = {
    "expediente": "Uno", "formato": "conocido", "pregunta": "¿Cuándo?", "esta": True, "error": "",
    "respuesta": "Hoy.", "correcta": True, "cita": False, "costo": 0.001, "segundos": 1.0,
    "llamadas": 2, "con_error": 0,
}  # fmt: skip


def test_aciertos_sin_medicion(client):
    assert "Todavía no hay una medición" in client.get(reverse("aciertos")).content.decode()


def test_aciertos_muestra_cada_falla(client):
    Medicion.objects.create(
        modelo="x", lecturas=[LECTURA], respuestas=[RESPUESTA], terminada=timezone.now()
    )
    html = client.get(reverse("aciertos")).content.decode()
    assert html.count("data-mal") == 3  # un dato, un error sin detectar y una cita
    for tipo in ("Pasó sin aviso", "Error no detectado", "Falsa alarma", "Cita en otro lugar"):
        assert tipo in html
    assert "<strong><b></strong>" not in html
    assert "hx-get" not in html


def test_aciertos_en_curso_solo_anima_lo_nuevo(client):
    m = Medicion.objects.create(modelo="x", lecturas=[LECTURA], por_leer=2)
    url = reverse("aciertos")
    vista = client.get(url).context["version"]
    assert client.get(url, {"vista": vista}, headers=HTMX).status_code == 204
    m.lecturas.append({**LECTURA, "datos": 2, "correctos": 2, "errores": 0, "detectados": 0})
    m.save()
    html = client.get(url, {"vista": vista}, headers=HTMX).content.decode()
    assert html.count("data-nueva") == 2
    assert "every 2s" in html


def test_las_plantillas_no_llevan_codigo_en_linea(settings):
    """La política de contenido lo bloquea en el navegador."""
    for plantilla in (settings.BASE_DIR / "templates").rglob("*.html"):
        assert not re.search(r"\son[a-z]+=|hx-on|javascript:|<script>", plantilla.read_text())


def test_los_nombres_llegan_completos_al_modelo(cuenta, dos):
    """Hay nombres con coma: sin comillas, el modelo los recorta y confunde dos expedientes."""
    dos.filter(nombre="Suministros Ceiba Azul").update(nombre="Ceiba, con diferencias")
    herramientas = Herramientas(Pregunta(dueno=cuenta, texto="x"), lambda *_: None)
    for accion in ("proponer_reporte", "listar_expedientes", "listar_observaciones"):
        assert "«Ceiba, con diferencias»" in str(herramientas.usar(accion, {}))
