import pytest

from ejemplos.generador import AVISO, EJEMPLOS, esperado, generar
from expedientes.alta_proveedor import ALTA_PROVEEDOR
from expedientes.lectura import leer_paginas
from ia.simulado import MotorSimulado


def test_hay_correctos_y_con_errores():
    assert sum(not e.errores for e in EJEMPLOS.values()) == 2
    assert sum(bool(e.errores) for e in EJEMPLOS.values()) == 3


@pytest.mark.parametrize("clave", EJEMPLOS)
def test_importes_cuadran_dentro_de_cada_documento(clave):
    for tipo in ("cotizacion", "factura"):
        d = EJEMPLOS[clave].documentos[tipo]
        assert d["subtotal"] + d["iva"] == d["total"]


def test_generar_es_repetible():
    assert generar(EJEMPLOS["completo"]) == generar(EJEMPLOS["completo"])


@pytest.mark.parametrize("clave", EJEMPLOS)
def test_cada_pagina_avisa_y_los_datos_coinciden_con_lo_esperado(clave, pdfs):
    respuestas = esperado(EJEMPLOS[clave])
    for nombre, pdf in pdfs[clave].items():
        paginas = leer_paginas(pdf, 40)
        assert all(AVISO in p for p in paginas)
        lectura = MotorSimulado().leer(paginas, ALTA_PROVEEDOR).lectura
        assert lectura.tipo == nombre.removesuffix(".pdf").replace("-", "_")
        leido = {c.campo: (c.valor, c.pagina) for c in lectura.campos}
        assert leido == respuestas[lectura.tipo]
