from datetime import date
from types import SimpleNamespace

import pytest

from ejemplos.generador import EJEMPLOS, esperado
from expedientes.alta_proveedor import ALTA_PROVEEDOR
from expedientes.models import DatoExtraido, Observacion
from expedientes.revision import DecisionNoValida, corregir, decidir, evaluar, revisar, validar

HOY = date(2026, 12, 30)
ESPERADO = {
    "completo": set(),
    "completo-2": set(),
    "total-distinto": {"total:factura"},
    "incompleto": {"falta:constancia_fiscal", "identificacion-vigente"},
    "rfc-distinto": {"rfc:factura", "domicilio:comprobante_domicilio"},
}


def documentos(clave, **cambios):
    """Documentos ya leídos, sin base de datos. `cambios`: factura__total="1"."""
    lista = []
    for i, (tipo, campos) in enumerate(esperado(EJEMPLOS[clave]).items(), 1):
        valores = {c: v for c, (v, _) in campos.items()}
        for ruta, valor in cambios.items():
            t, c = ruta.split("__")
            if t == tipo:
                valores[c] = valor
        datos = [
            SimpleNamespace(campo=c, valor=v, comprobado=True, motivo="")
            for c, v in valores.items()
            if v is not None
        ]
        lista.append(
            SimpleNamespace(
                pk=i, tipo=tipo, nombre=f"{tipo}.pdf", datos=SimpleNamespace(all=lambda d=datos: d)
            )
        )
    return lista


def reglas(docs, hoy=HOY):
    return {h.regla for h in evaluar(ALTA_PROVEEDOR, docs, hoy)}


@pytest.mark.parametrize("clave", EJEMPLOS)
def test_detecta_justo_los_errores_sembrados(clave):
    assert reglas(documentos(clave)) == ESPERADO[clave]
    assert len(ESPERADO[clave]) == len(EJEMPLOS[clave].errores)


@pytest.mark.parametrize(
    ("cambio", "regla"),
    [
        ({"cotizacion__iva": "1.00"}, "suma-cotizacion"),
        ({"contrato__monto": "1.00"}, "total:contrato"),
        ({"contrato__representante": "Otra Persona"}, "representante:contrato"),
        ({"cotizacion__vigencia": "2026-10-18"}, "cotizacion-vigente"),
        ({"factura__folio": None}, "sin-dato:factura.folio"),
    ],
)
def test_cada_regla(cambio, regla):
    assert reglas(documentos("completo", **cambio)) == {regla}


@pytest.mark.parametrize(
    "cambio",
    [
        {"factura__proveedor": "SUMINISTROS CEIBA AZUL SA DE CV"},
        {"factura__total": "22620"},
        {"cotizacion__vigencia": "2026-10-19"},
        {"identificacion__vigencia": "2026-12-30"},
    ],
)
def test_diferencias_que_no_importan(cambio):
    assert reglas(documentos("completo", **cambio)) == set()


def test_repetido_y_sin_tipo():
    docs = documentos("completo")
    docs[0].tipo = ""
    docs.append(docs[1])
    assert reglas(docs) == {"falta:contrato", "sin-tipo", "repetido:cotizacion"}


def test_dato_dudoso_no_se_compara():
    docs = documentos("completo", factura__total="1.00")
    next(d for d in docs[2].datos.all() if d.campo == "total").comprobado = False
    assert reglas(docs) == {"dudoso:factura.total"}


@pytest.mark.parametrize(
    ("formato", "escrito", "guardado"),
    [
        ("dinero", "$1,234.50", "1234.50"),
        ("fecha", "2026-01-31", "2026-01-31"),
        ("rfc", "sca180312qx4", "SCA180312QX4"),
        ("texto", "  Ana   Luna ", "Ana Luna"),
    ],
)
def test_validar_correccion(formato, escrito, guardado):
    assert validar(formato, escrito) == guardado


@pytest.mark.parametrize(
    ("formato", "escrito"),
    [
        ("dinero", "1 y 2"),
        ("dinero", "-5"),
        ("fecha", "31/01/2026"),
        ("rfc", "ABC"),
        ("texto", " "),
    ],
)
def test_correccion_no_valida(formato, escrito):
    with pytest.raises(DecisionNoValida):
        validar(formato, escrito)


@pytest.fixture
def con_error(expediente):
    """Expediente guardado cuya factura trae otro RFC y otro domicilio."""
    for tipo, campos in esperado(EJEMPLOS["rfc-distinto"]).items():
        d = expediente.documentos.create(nombre=tipo, tipo=tipo, estado="listo", paginas=3)
        for campo, (valor, pagina) in campos.items():
            d.datos.create(
                campo=campo, valor=valor, pagina=pagina, texto_origen=valor, comprobado=True
            )
    revisar(expediente.pk)
    return expediente


def test_repetir_conserva_decisiones(con_error):
    rfc = con_error.observaciones.get(regla="rfc:factura")
    decidir(rfc.pk, "descartar", "Pablo", "Es otra razón social")
    revisar(con_error.pk)
    assert con_error.observaciones.count() == 2
    rfc.refresh_from_db()
    assert (rfc.estado, rfc.vigente) == ("descartada", True)

    decidir(rfc.pk, "reabrir", "Pablo")
    rfc.refresh_from_db()
    assert rfc.pendiente
    assert [d.accion for d in rfc.decisiones.all()] == ["descartar", "reabrir"]


def test_corregir_revisa_de_nuevo_y_guarda_el_valor_anterior(con_error):
    rfc = con_error.observaciones.get(regla="rfc:factura")
    corregir(rfc.pk, rfc.origenes[0], "SCA180312QX4", "Pablo")
    rfc.refresh_from_db()
    assert (rfc.estado, rfc.vigente) == ("corregida", False)
    assert "SCA180312QX9 → SCA180312QX4" in rfc.decisiones.get().nota
    assert Observacion.objects.pendientes().get().regla == "domicilio:comprobante_domicilio"


def test_corregir_con_otro_error_crea_otra_observacion(con_error):
    rfc = con_error.observaciones.get(regla="rfc:factura")
    corregir(rfc.pk, rfc.origenes[0], "SCA180312QX7", "Pablo")
    assert con_error.observaciones.filter(regla="rfc:factura").count() == 2
    assert con_error.observaciones.pendientes().filter(regla="rfc:factura").count() == 1


def test_no_revisa_con_lecturas_en_curso(expediente):
    expediente.documentos.create(nombre="a", estado="leyendo")
    revisar(expediente.pk)
    assert not expediente.observaciones.exists()


@pytest.mark.parametrize(
    ("accion", "quien", "nota"),
    [
        ("descartar", "Pablo", ""),
        ("aceptar", "", ""),
        ("reabrir", "Pablo", ""),
        ("borrar", "P", ""),
    ],
)
def test_decision_no_valida(con_error, accion, quien, nota):
    with pytest.raises(DecisionNoValida):
        decidir(con_error.observaciones.first().pk, accion, quien, nota)


def test_no_corrige_datos_ajenos(con_error):
    rfc = con_error.observaciones.get(regla="rfc:factura")
    ajeno = {"documento": rfc.origenes[0]["documento"], "campo": "total"}
    with pytest.raises(DecisionNoValida):
        corregir(rfc.pk, ajeno, "1", "Pablo")


def test_deshacer_una_correccion_devuelve_el_dato(con_error):
    rfc = con_error.observaciones.get(regla="rfc:factura")
    corregir(rfc.pk, rfc.origenes[0], "SCA180312QX4", "Pablo")
    decidir(rfc.pk, "reabrir", "Pablo")
    rfc.refresh_from_db()
    assert rfc.pendiente
    dato = DatoExtraido.objects.get(documento=rfc.origenes[0]["documento"], campo="rfc")
    assert (dato.valor, dato.corregido_por) == ("SCA180312QX9", "")


def test_no_deshace_si_el_dato_volvio_a_cambiar(con_error):
    rfc = con_error.observaciones.get(regla="rfc:factura")
    corregir(rfc.pk, rfc.origenes[0], "SCA180312QX7", "Pablo")
    otra = con_error.observaciones.pendientes().get(regla="rfc:factura")
    corregir(otra.pk, otra.origenes[0], "SCA180312QX4", "Pablo")
    with pytest.raises(DecisionNoValida, match="volvió a cambiar"):
        decidir(rfc.pk, "reabrir", "Pablo")


def test_corregir_sin_resolver_no_cuenta_como_corregida(con_error):
    domicilio = con_error.observaciones.get(regla="domicilio:comprobante_domicilio")
    dato = DatoExtraido.objects.get(
        documento=domicilio.origenes[0]["documento"], campo=domicilio.origenes[0]["campo"]
    )
    with pytest.raises(DecisionNoValida, match="sigue igual"):
        corregir(domicilio.pk, domicilio.origenes[0], dato.valor.upper(), "Pablo")
    domicilio.refresh_from_db()
    assert domicilio.pendiente
