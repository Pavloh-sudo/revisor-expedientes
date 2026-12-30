import pytest

from expedientes.comprobacion import comprobar, copiar_del_documento

PAGINA = """El monto total es de $33,814.00, con impuestos.
Inicia el 1 de octubre de 2026.
RFC ABC180312QX4"""


@pytest.mark.parametrize(
    ("formato", "valor", "origen"),
    [
        ("dinero", "33814.00", "es de $33,814.00, con impuestos"),
        ("dinero", "33814", "$33,814.00"),
        ("fecha", "2026-10-01", "Inicia el 1 de octubre de 2026"),
        ("rfc", "ABC180312QX4", "RFC ABC180312QX4"),
        ("texto", "impuestos", "con IMPUESTOS.\n  Inicia el 1"),
    ],
)
def test_dato_correcto(formato, valor, origen):
    assert comprobar(formato, valor, origen, PAGINA) == ""


@pytest.mark.parametrize(
    ("formato", "valor", "origen", "motivo"),
    [
        ("dinero", "33814.00", "Total: $33,814.00", "no está en esa página"),
        ("dinero", "3381.40", "$33,814.00", "no coincide"),
        ("dinero", "mucho", "$33,814.00", "cantidad válida"),
        ("fecha", "2026-01-10", "Inicia el 1 de octubre de 2026", "no coincide"),
        ("fecha", "2026-13-01", "Inicia el 1 de octubre de 2026", "fecha válida"),
        ("rfc", "ABC18", "RFC ABC180312QX4", "forma de un RFC"),
        ("texto", "algo", "", "de dónde salió"),
    ],
)
def test_dato_por_revisar(formato, valor, origen, motivo):
    assert motivo in comprobar(formato, valor, origen, PAGINA)


def test_pagina_inexistente():
    assert comprobar("texto", "a", "a", None)


@pytest.mark.parametrize(
    ("valor", "resultado"),
    [
        ("R2tulos El Faro del Baj9o, S.A. de C.V.", "Rótulos El Faro del Bajío, S.A. de C.V."),
        ("Rótulos El Faro del Bajío, S.A. de C.V.", "Rótulos El Faro del Bajío, S.A. de C.V."),
        ("Otra Empresa Muy Distinta, S.A. de C.V.", "Otra Empresa Muy Distinta, S.A. de C.V."),
    ],
)
def test_manda_el_texto_del_documento(valor, resultado):
    origen = "Razón social: Rótulos El Faro del Bajío, S.A. de C.V."
    assert copiar_del_documento(valor, origen) == resultado
