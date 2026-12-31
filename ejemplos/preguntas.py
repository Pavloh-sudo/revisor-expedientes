"""Preguntas con su respuesta conocida. El código las califica; no hace falta otro modelo."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass
class Caso:
    expediente: str | None  # clave del ejemplo; None pregunta sobre todos
    texto: str
    # Todo lo que debe decir. Un texto con «|» acepta cualquiera de sus partes.
    dice: tuple = ()
    # Basta citar una: (tipo de documento, página) o la clave de una regla.
    cita: tuple = ()
    # Si el dato no está, lo correcto es decir que no se encontró.
    esta: bool = True


def _no_esta(expediente, texto, dice=(), cita=()):
    """`dice`: también se acepta explicar por qué no está."""
    return Caso(expediente, texto, dice, cita, esta=False)


CONTRATO = [("contrato", 1), ("contrato", 2), ("contrato", 3)]
CASOS = [
    # Formato conocido
    Caso("total-distinto", "¿Hasta cuándo dura el acuerdo con este proveedor?",
         (date(2027, 10, 15),), (CONTRATO[1],)),
    Caso("total-distinto", "¿Cuánto cobró el proveedor en la factura, ya con impuestos?",
         (Decimal("19673.60"),), (("factura", 1),)),
    Caso("total-distinto", "¿La factura cobra lo mismo que se cotizó?",
         (Decimal("19673.60"), Decimal("17817.60")),
         ("total:factura", ("factura", 1), ("cotizacion", 1))),
    Caso("total-distinto", "¿Con cuánta anticipación hay que avisar para salirse del contrato?",
         ("treinta dias|30 dias",), (CONTRATO[1],)),
    Caso("total-distinto", "¿Quién firma por el proveedor?",
         ("Tomás Arriaga Luna",), (CONTRATO[0], ("identificacion", 1))),
    _no_esta("total-distinto", "¿Qué multa hay por entregar tarde?"),
    Caso("completo", "¿A qué hora reciben la mercancía?", ("9 a 14|9:00 a 14:00",), (CONTRATO[1],)),
    Caso("completo", "¿Cuál es el RFC del proveedor?", ("SCA180312QX4",),
         (("constancia_fiscal", 1), CONTRATO[0], ("factura", 1))),
    Caso("completo", "¿Cuántos cascos se compraron y a qué precio cada uno?",
         ("25", Decimal("310.00")), (("factura", 1), ("cotizacion", 1))),
    Caso("completo", "¿Hay algo por resolver?",
         ("nada pendiente|no hay|ninguna|nada por resolver",), ("expediente",)),
    _no_esta("completo", "¿Cuál es el teléfono del proveedor?"),
    Caso("incompleto", "¿Qué documento hace falta?", ("constancia",), ("falta:constancia_fiscal",)),
    Caso("incompleto", "¿La identificación del representante sigue sirviendo?",
         ("vencida|vencio|termino|caduc|expiro|ya no|no sigue|fuera de vigencia",),
         ("identificacion-vigente", ("identificacion", 1))),
    _no_esta("incompleto", "¿En qué régimen fiscal está el proveedor?",
             ("constancia",), ("falta:constancia_fiscal",)),
    Caso("rfc-distinto", "¿Qué RFC trae la factura?", ("SCA180312QX9",),
         ("rfc:factura", ("factura", 1))),
    Caso("rfc-distinto", "¿Qué dirección viene en el recibo de luz?",
         ("Magnolia 204",), ("domicilio:comprobante_domicilio", ("comprobante_domicilio", 1))),
    Caso("completo-2", "¿Cuántos días tenemos para pagar una factura?",
         ("treinta dias|30 dias",), (CONTRATO[2],)),
    _no_esta("completo-2", "¿A qué cuenta bancaria se le deposita?"),
    # Formato nuevo
    Caso("otro-completo", "¿Cuándo se acaba el convenio?", (date(2027, 11, 16),), (CONTRATO[0],)),
    Caso("otro-completo", "¿Qué pasa si se atrasan con una entrega?",
         ("2%", Decimal("5000.00")), (CONTRATO[0],)),
    Caso("otro-completo", "¿De cuánto es el anticipo?", (Decimal("6751.20"),), (CONTRATO[1],)),
    Caso("otro-suma", "¿Cuál es el RFC de quien compra?", ("ICP100203AB1",),
         (CONTRATO[0], ("factura", 1))),
    Caso("otro-suma", "¿Qué tiene mal la factura?", (Decimal("24616.60"),),
         ("suma-factura", "total:factura", ("factura", 1))),
    Caso("otro-suma", "¿Cuándo vence el pago de la factura?",
         (date(2026, 11, 18),), (("factura", 1),)),
    _no_esta("otro-persona", "¿Qué folio tiene la cotización?",
             ("no aparece|no trae|sin folio",), ("sin-dato:cotizacion.folio",)),
    Caso("otro-persona", "¿De quién es la credencial?",
         ("Octavio Reyes Salas",), (("identificacion", 1), "representante:contrato")),
    # Sobre todos
    Caso(None, "¿A qué expediente le falta la constancia fiscal?",
         ("Herramientas Nopal Verde, incompleto",), ("falta:constancia_fiscal",)),
    Caso(None, "¿Quién vende taladros?", ("Nopal Verde",), (("factura", 1), ("cotizacion", 1))),
    Caso(None, "¿Qué proveedores facturaron algo distinto de lo que cotizaron?",
         ("Faro del Bajío", "Delta Nevado"), ("total:factura",)),
    _no_esta(None, "¿Qué proveedor tiene certificación ISO 9001?",
             ("ningun|no se encontro|no hay",)),
]  # fmt: skip
