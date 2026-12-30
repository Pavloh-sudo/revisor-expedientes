"""Motor sin IA. Solo entiende los documentos de `ejemplos/`: sirve para la demo y las pruebas."""

import re
from decimal import Decimal

from expedientes.comprobacion import fechas, importes

from .base import CampoLeido, Lectura, Respuesta

_EMPRESA = r"([^\n]+?C\.V\.)"
_IMPORTES = {
    "subtotal": r"Subtotal: (\S+)",
    "iva": r"IVA \(16%\): (\S+)",
    "total": r"\bTotal: (\S+)",
}
REGLAS = {
    "contrato": {
        "proveedor": r"cliente,\s+y\s+([\s\S]+?C\.V\.),\s+como\s+proveedor",
        "rfc": r"con RFC (\w+)",
        "representante": r"Lo representa legalmente ([^,\n]+)",
        "fecha_inicio": r"El contrato inicia el ([^.\n]+)",
        "fecha_fin": r"El contrato termina el ([^.\n]+)",
        "monto": r"El monto total del contrato es de (\$[\d,.]+\d)",
    },
    "cotizacion": {
        "folio": r"Folio: (\S+)",
        "proveedor": r"Proveedor: " + _EMPRESA,
        "fecha": r"Fecha: (\S+)",
        "vigencia": r"Válida hasta: (\S+)",
        **_IMPORTES,
    },
    "factura": {
        "folio": r"Folio: (\S+)",
        "proveedor": r"Emisor: " + _EMPRESA,
        "rfc": r"RFC del emisor: (\w+)",
        "fecha": r"Fecha: (\S+)",
        **_IMPORTES,
    },
    "constancia_fiscal": {
        "proveedor": r"Razón social: " + _EMPRESA,
        "rfc": r"RFC: (\w+)",
        "regimen": r"Régimen: ([^\n]+)",
        "domicilio": r"Domicilio fiscal: ([^\n]+)",
        "fecha": r"Fecha de emisión: (\S+)",
    },
    "identificacion": {
        "nombre": r"Nombre: ([^\n]+)",
        "clave": r"Número: (\S+)",
        "vigencia": r"Vigencia: (\S+)",
    },
    "comprobante_domicilio": {
        "titular": r"Titular: ([^\n]+)",
        "domicilio": r"Domicilio: ([^\n]+)",
        "fecha": r"Fecha de emisión: (\S+)",
    },
}
TITULOS = {
    "Contrato de suministro": "contrato",
    "Cotización": "cotizacion",
    "Factura": "factura",
    "Constancia de situación fiscal": "constancia_fiscal",
    "Identificación de ejemplo": "identificacion",
    "Comprobante de domicilio": "comprobante_domicilio",
}


class MotorSimulado:
    modelo = "simulado"

    def leer(self, paginas, definicion):
        lineas = {linea.strip() for linea in paginas[0].splitlines()[:6]}
        tipo = next((t for titulo, t in TITULOS.items() if titulo in lineas), "desconocido")
        formatos = {
            c["clave"]: c["formato"]
            for d in definicion["documentos"]
            if d["clave"] == tipo
            for c in d["campos"]
        }
        campos = []
        for campo, formato in formatos.items():
            for numero, texto in enumerate(paginas, 1):
                if hallado := re.search(REGLAS[tipo][campo], texto):
                    valor = self._valor(formato, hallado[1].strip())
                    campos.append(
                        CampoLeido(
                            campo=campo, valor=valor, pagina=numero, texto_origen=hallado[0].strip()
                        )
                    )
                    break
        return Respuesta(Lectura(tipo=tipo, campos=campos), costo_estimado=Decimal(0))

    @staticmethod
    def _valor(formato, texto):
        if formato == "dinero":
            return str(next(iter(importes(texto)), texto))
        if formato == "fecha":
            return next((f.isoformat() for f in fechas(texto)), texto)
        return " ".join(texto.split())
