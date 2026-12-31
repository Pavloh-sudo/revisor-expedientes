"""Los mismos seis documentos, como los escribiría otra empresa.

Cambian las palabras, el orden y las fechas, y hay datos parecidos que no son los que se piden:
el RFC del cliente, un anticipo, una multa y otras fechas.
"""

from datetime import timedelta
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, Table

from .generador import CHICO, MESES, SECCION, _corta, _dinero, _larga, _p, _titulo

CLIENTE = "Industrias Colibrí de Papel, S.A. de C.V."
RFC_CLIENTE = "ICP100203AB1"


def anticipo(d):
    return (Decimal(d["monto"]) * Decimal("0.3")).quantize(Decimal("0.01"))


def _con_mes(f):
    return f"{f.day:02d}-{MESES[f.month - 1][:3]}-{f.year}"


def _contrato(d):
    return [
        _titulo("Convenio de abastecimiento"),
        _p(
            f"Reunidos {CLIENTE}, con Registro Federal de Contribuyentes {RFC_CLIENTE} (el "
            f"Comprador), y {d['proveedor']}, con Registro Federal de Contribuyentes {d['rfc']} "
            f"(el Abastecedor), acuerdan lo siguiente."
        ),
        Paragraph("1. Duración", SECCION),
        _p(
            f"Este convenio surte efectos desde el {_larga(d['fecha_inicio'])} y hasta el "
            f"{_larga(d['fecha_fin'])}, sin renovación automática."
        ),
        Paragraph("2. Retrasos", SECCION),
        _p(
            "Por cada semana de retraso en una entrega se descontará el 2% del valor de los bienes "
            "pendientes, con un tope de $5,000.00."
        ),
        PageBreak(),
        Paragraph("3. Contraprestación", SECCION),
        _p(
            f"El Comprador pagará {_dinero(d['monto'])}, impuestos incluidos. De esa cantidad, "
            f"entregará {_dinero(anticipo(d))} como anticipo al firmar."
        ),
        Paragraph("4. Firmas", SECCION),
        _p(f"Por el Comprador: Elena Cordero Paz. Por el Abastecedor: {d['representante']}."),
    ]


def _renglones(d):
    filas = [["Cant.", "Descripción", "P. unitario", "Monto"]]
    filas += [
        [str(c), n, _dinero(p), _dinero(Decimal(c) * Decimal(p))] for n, c, p in d["partidas"]
    ]
    return Table(
        filas,
        colWidths=[20 * mm, 82 * mm, 34 * mm, 34 * mm],
        hAlign="LEFT",
        spaceBefore=8,
        spaceAfter=14,
        style=[
            ("FONT", (0, 0), (-1, -1), "Helvetica", 9.5),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
            ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ],
    )


def _cierre(d):
    return [
        _p(f"Importe neto {_dinero(d['subtotal'])}"),
        _p(f"Impuesto trasladado (IVA) {_dinero(d['iva'])}"),
        _p(f"<b>Importe a pagar {_dinero(d['total'])}</b>"),
    ]


def _cotizacion(d):
    folio = [_p(f"Referencia {d['folio']}")] if "folio" in d else []
    return [
        _titulo("Propuesta económica"),
        *folio,
        _p(f"Preparada para {CLIENTE}"),
        _p(f"Elaboró: {d['proveedor']}, el {_con_mes(d['fecha'])}"),
        _renglones(d),
        *_cierre(d),
        _p(f"Estos precios se respetan hasta el {_con_mes(d['vigencia'])}."),
    ]


def _factura(d):
    return [
        _titulo("Comprobante fiscal de venta"),
        _p(f"Receptor: {CLIENTE}, RFC {RFC_CLIENTE}"),
        _p(f"Expide: {d['proveedor']}, RFC {d['rfc']}"),
        _p(f"No. {d['folio']}. Expedido el {_larga(d['fecha'])}."),
        _p(f"Fecha límite de pago: {_larga(d['fecha'] + timedelta(days=30))}."),
        _renglones(d),
        *_cierre(d),
    ]


def _constancia(d):
    return [
        _titulo("Datos del contribuyente"),
        Paragraph("Formato de ejemplo. No lo emitió ninguna autoridad.", CHICO),
        _p(f"{d['rfc']}"),
        _p(f"Denominación o razón social: {d['proveedor']}"),
        _p(f"Domicilio registrado: {d['domicilio']}"),
        _p(f"Régimen en el que tributa: {d['regimen']}"),
        _p(f"Lugar y fecha de emisión: Ciudad Inventada, a {_larga(d['fecha'])}"),
    ]


def _identificacion(d):
    return [
        _titulo("Credencial de ejemplo"),
        Paragraph("No es una identificación oficial ni imita a ninguna.", CHICO),
        _p(f"Titular {d['nombre']}"),
        _p(f"Credencial {d['clave']}"),
        _p("Expedida 04/02/2022"),
        _p(f"Vence {_corta(d['vigencia'])}"),
    ]


def _comprobante(d):
    return [
        _titulo("Recibo de agua Río Inventado"),
        _p(f"Usuario: {d['titular']}"),
        _p(f"Dirección del servicio: {d['domicilio']}"),
        _p(f"Emitido: {_con_mes(d['fecha'])}. Pague antes del 05-oct-2026."),
        _p("Importe del periodo: $1,284.00"),
    ]


PLANTILLAS = {
    "contrato": _contrato, "cotizacion": _cotizacion, "factura": _factura,
    "constancia_fiscal": _constancia, "identificacion": _identificacion,
    "comprobante_domicilio": _comprobante,
}  # fmt: skip
