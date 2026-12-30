"""Expedientes inventados de alta de proveedor, con su respuesta esperada."""

import io
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table

MESES = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
).split()
AVISO = "Documento inventado para demostración. Sin validez."


@dataclass
class Ejemplo:
    clave: str
    nombre: str
    descripcion: str
    documentos: dict  # tipo -> {campo: valor}
    errores: list = field(default_factory=list)  # lo que la fase 2 debe detectar


def _base(empresa, rfc, representante, calle, partidas, inicio, folio):
    subtotal = sum(Decimal(c) * Decimal(p) for _, c, p in partidas)
    iva = (subtotal * Decimal("0.16")).quantize(Decimal("0.01"))
    importes = {"subtotal": subtotal, "iva": iva, "total": subtotal + iva, "partidas": partidas}
    return {
        "contrato": {
            "proveedor": empresa,
            "rfc": rfc,
            "representante": representante,
            "fecha_inicio": inicio,
            "fecha_fin": inicio.replace(year=inicio.year + 1),
            "monto": subtotal + iva,
        },
        "cotizacion": {
            "folio": f"COT-{folio}",
            "proveedor": empresa,
            "fecha": date(2026, 9, 7),
            "vigencia": date(2026, 12, 7),
            **importes,
        },
        "factura": {
            "folio": f"F-{folio + 320}",
            "proveedor": empresa,
            "rfc": rfc,
            "fecha": date(2026, 10, 19),
            **importes,
        },
        "constancia_fiscal": {
            "proveedor": empresa,
            "rfc": rfc,
            "regimen": "General de Ley Personas Morales",
            "domicilio": calle,
            "fecha": date(2026, 9, 1),
        },
        "identificacion": {
            "nombre": representante,
            "clave": f"ID-{folio * 7919 % 1000000:06d}",
            "vigencia": date(2031, 12, 31),
        },
        "comprobante_domicilio": {
            "titular": empresa,
            "domicilio": calle,
            "fecha": date(2026, 9, 18),
        },
    }


def _ejemplos():
    ceiba = _base(
        "Suministros Ceiba Azul, S.A. de C.V.", "SCA180312QX4", "Marina Olvera Tapia",
        "Calle Jacaranda 118, Colonia Inventada, Puebla",
        [("Caja de guantes de nitrilo", 40, "185.00"), ("Lentes de protección", 60, "72.50"),
         ("Casco con barbiquejo", 25, "310.00")],
        date(2026, 10, 1), 1041,
    )  # fmt: skip
    faro = _base(
        "Rótulos El Faro del Bajío, S.A. de C.V.", "RFB150824LM7", "Tomás Arriaga Luna",
        "Avenida Molino Viejo 52, Colonia Ficticia, León",
        [("Señal de ruta de evacuación", 80, "96.00"), ("Letrero de acceso", 12, "640.00")],
        date(2026, 10, 15), 1077,
    )  # fmt: skip
    nopal = _base(
        "Herramientas Nopal Verde, S.A. de C.V.", "HNV190605TK2", "Rebeca Solís Marín",
        "Calle Cantera 9, Colonia Imaginaria, Querétaro",
        [("Juego de llaves combinadas", 15, "890.00"), ("Taladro de banco", 2, "6450.00")],
        date(2026, 11, 1), 1102,
    )  # fmt: skip

    total_distinto = deepcopy(faro)
    # 80 x 96 + 14 x 640 + 320 = 16,960: la factura suma bien, pero cobra más de lo cotizado.
    total_distinto["factura"] |= {
        "partidas": [
            ("Señal de ruta de evacuación", 80, "96.00"),
            ("Letrero de acceso", 14, "640.00"),
            ("Maniobras de entrega", 1, "320.00"),
        ],
        "subtotal": Decimal("16960.00"),
        "iva": Decimal("2713.60"),
        "total": Decimal("19673.60"),
    }

    incompleto = deepcopy(nopal)
    del incompleto["constancia_fiscal"]
    incompleto["identificacion"]["vigencia"] = date(2025, 12, 31)

    rfc_distinto = deepcopy(ceiba)
    rfc_distinto["factura"]["rfc"] = "SCA180312QX9"
    rfc_distinto["comprobante_domicilio"]["domicilio"] = (
        "Calle Magnolia 204, Colonia Inventada, Puebla"
    )

    return [
        Ejemplo("completo", "Suministros Ceiba Azul", "Seis documentos, todo coincide", ceiba),
        Ejemplo("completo-2", "Herramientas Nopal Verde", "Otro proveedor sin errores", nopal),
        Ejemplo(
            "total-distinto", "Rótulos El Faro del Bajío", "La factura no cuadra con la cotización",
            total_distinto, ["El total de la factura no coincide con la cotización"],
        ),
        Ejemplo(
            "incompleto", "Herramientas Nopal Verde, incompleto",
            "Falta un documento y otro ya venció", incompleto,
            ["Falta la constancia fiscal", "La identificación está vencida"],
        ),
        Ejemplo(
            "rfc-distinto", "Suministros Ceiba Azul, con diferencias",
            "El RFC y el domicilio cambian entre documentos", rfc_distinto,
            ["El RFC de la factura no coincide", "El domicilio no coincide con la constancia"],
        ),
    ]  # fmt: skip


EJEMPLOS = {e.clave: e for e in _ejemplos()}

# En qué página queda cada dato. Todo lo demás está en la 1.
PAGINAS = {("contrato", "fecha_inicio"): 2, ("contrato", "fecha_fin"): 2, ("contrato", "monto"): 3}


def esperado(ejemplo):
    """{tipo: {campo: (valor como texto, página)}}"""
    return {
        tipo: {
            campo: (str(valor), PAGINAS.get((tipo, campo), 1))
            for campo, valor in datos.items()
            if campo != "partidas"
        }
        for tipo, datos in ejemplo.documentos.items()
    }


def generar(ejemplo):
    """Devuelve {nombre de archivo: bytes del PDF}."""
    return {
        f"{tipo.replace('_', '-')}.pdf": _pdf(PLANTILLAS[tipo](datos), COLORES[tipo])
        for tipo, datos in ejemplo.documentos.items()
    }


# --- Dibujo ---------------------------------------------------------------

COLORES = {
    "contrato": "#1f2937", "cotizacion": "#0f766e", "factura": "#1d4ed8",
    "constancia_fiscal": "#7f1d1d", "identificacion": "#4d7c0f", "comprobante_domicilio": "#b45309",
}  # fmt: skip
TEXTO = ParagraphStyle("texto", fontName="Helvetica", fontSize=10.5, leading=16, spaceAfter=7)
CHICO = ParagraphStyle("chico", parent=TEXTO, fontSize=9, leading=13, textColor="#555555")
SECCION = ParagraphStyle("seccion", parent=TEXTO, fontName="Helvetica-Bold", spaceBefore=10)


def _titulo(texto):
    estilo = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=19, leading=25, spaceAfter=12)
    return Paragraph(texto, estilo)


def _p(texto):
    return Paragraph(texto, TEXTO)


def _dinero(valor):
    return f"${Decimal(valor):,.2f}"


def _corta(f):
    return f.strftime("%d/%m/%Y")


def _larga(f):
    return f"{f.day} de {MESES[f.month - 1]} de {f.year}"


def _pdf(contenido, color):
    def marco(lienzo, doc):
        lienzo.setFillColor(colors.HexColor(color))
        lienzo.rect(0, letter[1] - 9 * mm, letter[0], 9 * mm, stroke=0, fill=1)
        lienzo.setFont("Helvetica", 8)
        lienzo.setFillColor(colors.HexColor("#666666"))
        lienzo.drawString(22 * mm, 12 * mm, AVISO)
        lienzo.drawRightString(letter[0] - 22 * mm, 12 * mm, f"Página {doc.page}")

    salida = io.BytesIO()
    documento = SimpleDocTemplate(
        salida, pagesize=letter, leftMargin=22 * mm, rightMargin=22 * mm,
        topMargin=24 * mm, bottomMargin=24 * mm, title="Documento de ejemplo", invariant=1,
    )  # fmt: skip
    documento.build(contenido, onFirstPage=marco, onLaterPages=marco)
    return salida.getvalue()


def _contrato(d):
    return [
        _titulo("Contrato de suministro"),
        _p(
            f"Contrato que celebran Industrias Colibrí de Papel, S.A. de C.V., como cliente, y "
            f"<b>{d['proveedor']}</b>, como proveedor."
        ),
        Paragraph("Declaraciones del proveedor", SECCION),
        _p(f"Está inscrito en el registro fiscal con RFC {d['rfc']}."),
        _p(f"Lo representa legalmente {d['representante']}, con facultades suficientes."),
        _p("Cuenta con personal, equipo y experiencia para cumplir este contrato."),
        Paragraph("Primera. Objeto", SECCION),
        _p("El proveedor entregará los bienes descritos en la cotización que acepte el cliente."),
        PageBreak(),
        Paragraph("Segunda. Entregas", SECCION),
        _p("Las entregas se harán en el almacén del cliente, de lunes a viernes, de 9 a 14 horas."),
        Paragraph("Tercera. Vigencia", SECCION),
        _p(f"El contrato inicia el {_larga(d['fecha_inicio'])}."),
        _p(f"El contrato termina el {_larga(d['fecha_fin'])}."),
        _p("Cualquiera de las partes puede terminarlo con aviso de treinta días."),
        PageBreak(),
        Paragraph("Cuarta. Precio", SECCION),
        _p(f"El monto total del contrato es de {_dinero(d['monto'])}, con impuestos incluidos."),
        _p("El pago se hará a los treinta días de recibir la factura."),
        Paragraph("Quinta. Confidencialidad", SECCION),
        _p("Las partes protegerán la información que reciban por este contrato."),
        Spacer(1, 26 * mm),
        Table([["_" * 28, "_" * 28], ["Por el cliente", "Por el proveedor"]], hAlign="LEFT"),
    ]


def _partidas(d):
    filas = [["Concepto", "Cantidad", "Precio", "Importe"]]
    filas += [
        [n, str(c), _dinero(p), _dinero(Decimal(c) * Decimal(p))] for n, c, p in d["partidas"]
    ]
    return Table(
        filas,
        colWidths=[78 * mm, 24 * mm, 32 * mm, 36 * mm],
        hAlign="LEFT",
        spaceBefore=8,
        spaceAfter=14,
        style=[
            ("FONT", (0, 0), (-1, -1), "Helvetica", 9.5),
            ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9.5),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ],
    )


def _importes(d):
    return [
        _p(f"Subtotal: {_dinero(d['subtotal'])}"),
        _p(f"IVA (16%): {_dinero(d['iva'])}"),
        _p(f"<b>Total: {_dinero(d['total'])}</b>"),
    ]


def _cotizacion(d):
    return [
        _titulo("Cotización"),
        _p(f"Folio: {d['folio']}"),
        _p(f"Proveedor: {d['proveedor']}"),
        _p(f"Fecha: {_corta(d['fecha'])}"),
        _p(f"Válida hasta: {_corta(d['vigencia'])}"),
        _partidas(d),
        *_importes(d),
    ]


def _factura(d):
    return [
        _titulo("Factura"),
        _p(f"Folio: {d['folio']}"),
        _p(f"Emisor: {d['proveedor']}"),
        _p(f"RFC del emisor: {d['rfc']}"),
        _p(f"Fecha: {_corta(d['fecha'])}"),
        _p("Cliente: Industrias Colibrí de Papel, S.A. de C.V."),
        _partidas(d),
        *_importes(d),
    ]


def _constancia(d):
    return [
        _titulo("Constancia de situación fiscal"),
        Paragraph("Formato de ejemplo. No la emitió ninguna autoridad.", CHICO),
        _p(f"Razón social: {d['proveedor']}"),
        _p(f"RFC: {d['rfc']}"),
        _p(f"Régimen: {d['regimen']}"),
        _p(f"Domicilio fiscal: {d['domicilio']}"),
        _p(f"Fecha de emisión: {_corta(d['fecha'])}"),
    ]


def _identificacion(d):
    return [
        _titulo("Identificación de ejemplo"),
        Paragraph("No es una identificación oficial ni imita a ninguna.", CHICO),
        _p(f"Nombre: {d['nombre']}"),
        _p(f"Número: {d['clave']}"),
        _p(f"Vigencia: {_corta(d['vigencia'])}"),
    ]


def _comprobante(d):
    return [
        _titulo("Comprobante de domicilio"),
        _p("Servicio de energía Luz Inventada"),
        _p(f"Titular: {d['titular']}"),
        _p(f"Domicilio: {d['domicilio']}"),
        _p(f"Fecha de emisión: {_corta(d['fecha'])}"),
        _p("Consumo del periodo: 412 kWh"),
    ]


PLANTILLAS = {
    "contrato": _contrato, "cotizacion": _cotizacion, "factura": _factura,
    "constancia_fiscal": _constancia, "identificacion": _identificacion,
    "comprobante_domicilio": _comprobante,
}  # fmt: skip
