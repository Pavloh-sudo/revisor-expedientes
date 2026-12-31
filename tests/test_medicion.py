from datetime import date
from decimal import Decimal

import pytest
from django.core.management import call_command

from ejemplos.generador import MEDICION, esperado, generar
from ejemplos.preguntas import CASOS, Caso
from expedientes.comprobacion import sin_acentos
from expedientes.lectura import leer_paginas
from expedientes.medicion import _dice, calificar_lectura, calificar_respuesta, resumir
from expedientes.models import Cuenta, DatoExtraido, Expediente, Medicion, Pregunta


@pytest.fixture(scope="module")
def paginas():
    return {
        clave: {n: leer_paginas(pdf, 40) for n, pdf in generar(e).items()}
        for clave, e in MEDICION.items()
    }


@pytest.mark.parametrize("clave", MEDICION)
def test_cada_valor_esperado_esta_en_su_pagina(clave, paginas):
    """Si la respuesta conocida estuviera mal, la medición mentiría."""
    for tipo, campos in esperado(MEDICION[clave]).items():
        for campo, (valor, pagina) in campos.items():
            texto = paginas[clave][f"{tipo.replace('_', '-')}.pdf"][pagina - 1]
            if campo in ("subtotal", "iva", "total", "monto"):
                assert _dice(texto, Decimal(valor))
            elif "fecha" in campo or campo == "vigencia":
                mes = "ene feb mar abr may jun jul ago sep oct nov dic".split()
                f = date.fromisoformat(valor)
                corta = f"{f.day:02d}-{mes[f.month - 1]}-{f.year}"
                assert _dice(texto, f) or corta in texto
            else:
                assert valor in " ".join(texto.split())


@pytest.mark.parametrize("caso", [c for c in CASOS if c.expediente and c.esta], ids=str)
def test_cada_respuesta_esperada_sale_de_los_documentos(caso, paginas):
    junto = " ".join(" ".join(p) for p in paginas[caso.expediente].values())
    if isinstance(caso.cita[0], tuple):
        for valor in caso.dice:
            assert _dice(" ".join(junto.split()), valor)


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("tipo")
def test_mide_de_principio_a_fin_y_no_deja_rastro(capsys):
    call_command("medir", formato="conocido")
    medicion = Medicion.objects.get()
    total = resumir(medicion)
    assert medicion.terminada and not medicion.corriendo
    assert total["datos"][0] == total["datos"][1] > 100
    assert total["errores"] == (5, 5)
    assert (total["falsas"], total["sin_aviso"]) == (0, 0)
    assert total["respuestas"][1] == 18
    assert "| Datos bien leídos |" in capsys.readouterr().out
    assert not Expediente.objects.exists() and not Cuenta.objects.exists()


@pytest.fixture
def leido(expediente):
    """El expediente «total-distinto», bien leído."""
    for tipo, campos in esperado(MEDICION["total-distinto"]).items():
        nombre = f"{tipo.replace('_', '-')}.pdf"
        d = expediente.documentos.create(nombre=nombre, tipo=tipo, estado="listo", paginas=3)
        for campo, (valor, pagina) in campos.items():
            d.datos.create(campo=campo, valor=valor, pagina=pagina, comprobado=True)
    expediente.observaciones.create(regla="total:factura", huella="1", gravedad=1, titulo="Total")
    return expediente


def test_distingue_el_error_avisado_del_que_pasa_callado(leido):
    ejemplo = MEDICION["total-distinto"]
    bien = calificar_lectura(leido, ejemplo)
    assert (bien["correctos"], bien["fallas"], bien["detectados"]) == (bien["datos"], [], 1)

    rfc = DatoExtraido.objects.filter(campo="rfc", documento__tipo="factura")
    rfc.update(valor="AAA010101AA1")
    leido.documentos.get(tipo="contrato").datos.filter(campo="monto").update(
        valor="1", comprobado=False
    )
    leido.documentos.get(tipo="factura").datos.filter(campo="folio").delete()
    mal = calificar_lectura(leido, ejemplo)
    assert mal["correctos"] == mal["datos"] - 3
    assert mal["sin_aviso"] == 1
    assert [f["obtuvo"] for f in mal["fallas"] if f["sin_aviso"]] == ["AAA010101AA1"]


def test_falsa_alarma_y_error_no_detectado(leido):
    leido.observaciones.update(regla="rfc:factura", titulo="RFC: no coincide")
    r = calificar_lectura(leido, MEDICION["total-distinto"])
    assert (r["detectados"], r["falsas"]) == (0, ["RFC: no coincide"])
    assert len(r["no_detectados"]) == 1


def respondida(expediente, texto, pagina=2, estado="lista"):
    contrato = expediente.documentos.get(tipo="contrato")
    cita = {"tipo": "pagina", "documento": contrato.pk, "pagina": pagina, "texto": "x"}
    frases = [{"texto": texto, "citas": [cita]}] if texto else []
    return Pregunta(expediente=expediente, estado=estado, frases=frases)


@pytest.mark.parametrize(
    ("texto", "pagina", "esta", "correcta", "cita"),
    [
        ("Termina el 15 de octubre de 2027.", 2, True, True, True),
        ("Termina el 15/10/2027.", 1, True, True, False),
        ("Termina el 16/10/2027.", 2, True, False, None),
        ("", 2, True, False, None),
        ("", 2, False, True, None),
        ("La multa es de 15 días.", 2, False, False, None),
    ],
)
def test_calificar_respuesta(leido, texto, pagina, esta, correcta, cita):
    caso = Caso("x", "¿?", (date(2027, 10, 15),) if esta else (), (("contrato", 2),), esta)
    r = calificar_respuesta(respondida(leido, texto, pagina), caso)
    assert r == {"correcta": correcta, "cita": cita}


def test_un_error_del_servicio_no_cuenta_como_no_encontrado(leido):
    caso = Caso("x", "¿?", esta=False)
    assert not calificar_respuesta(respondida(leido, "", estado="error"), caso)["correcta"]


def test_textos_sin_acentos():
    assert _dice("Avisar con TREINTA DÍAS", "treinta dias|30 dias")
    assert sin_acentos("Días") == "dias"


@pytest.mark.parametrize(
    ("pregunta", "respuesta", "bien"),
    [
        ("identificación del representante sigue", "No, porque terminó el 31/12/2025.", True),
        ("identificación del representante sigue", "Tiene una vigencia del 31/12/2025.", False),
        ("ISO 9001", "No se encontró ningún proveedor con esa certificación.", True),
        ("ISO 9001", "Herramientas Nopal Verde.", False),
        ("le falta la constancia", "A Herramientas Nopal Verde.", False),
    ],
)
def test_respuestas_vistas_al_medir(pregunta, respuesta, bien):
    caso = next(c for c in CASOS if pregunta in c.texto)
    frases = [{"texto": respuesta, "citas": []}]
    hecha = Pregunta(estado=Pregunta.Estado.LISTA, frases=frases)
    assert calificar_respuesta(hecha, caso)["correcta"] is bien
