"""Definición del primer tipo de expediente. La migración la guarda en la base."""


def _doc(clave, nombre, /, **campos):
    return {
        "clave": clave,
        "nombre": nombre,
        "campos": [{"clave": c, "nombre": n, "formato": f} for c, (n, f) in campos.items()],
    }


_RFC = ("RFC", "rfc")
_PROVEEDOR = ("Proveedor", "texto")
_IMPORTES = {
    "subtotal": ("Subtotal", "dinero"),
    "iva": ("IVA", "dinero"),
    "total": ("Total", "dinero"),
}

ALTA_PROVEEDOR = {
    "documentos": [
        _doc(
            "contrato",
            "Contrato",
            proveedor=_PROVEEDOR,
            rfc=_RFC,
            representante=("Representante legal", "texto"),
            fecha_inicio=("Inicio de vigencia", "fecha"),
            fecha_fin=("Fin de vigencia", "fecha"),
            monto=("Monto del contrato", "dinero"),
        ),
        _doc(
            "cotizacion",
            "Cotización",
            folio=("Folio", "texto"),
            proveedor=_PROVEEDOR,
            fecha=("Fecha", "fecha"),
            vigencia=("Válida hasta", "fecha"),
            **_IMPORTES,
        ),
        _doc(
            "factura",
            "Factura",
            folio=("Folio", "texto"),
            proveedor=_PROVEEDOR,
            rfc=_RFC,
            fecha=("Fecha", "fecha"),
            **_IMPORTES,
        ),
        _doc(
            "constancia_fiscal",
            "Constancia fiscal",
            proveedor=("Razón social", "texto"),
            rfc=_RFC,
            regimen=("Régimen", "texto"),
            domicilio=("Domicilio fiscal", "texto"),
            fecha=("Fecha de emisión", "fecha"),
        ),
        _doc(
            "identificacion",
            "Identificación",
            nombre=("Nombre", "texto"),
            clave=("Número", "texto"),
            vigencia=("Vigencia", "fecha"),
        ),
        _doc(
            "comprobante_domicilio",
            "Comprobante de domicilio",
            titular=("Titular", "texto"),
            domicilio=("Domicilio", "texto"),
            fecha=("Fecha de emisión", "fecha"),
        ),
    ],
    # Los campos se escriben documento.campo. En `iguales`, el primero que exista es la referencia.
    "reglas": [
        {
            "clave": "suma-cotizacion",
            "tipo": "suma",
            "partes": ["cotizacion.subtotal", "cotizacion.iva"],
            "total": "cotizacion.total",
        },
        {
            "clave": "suma-factura",
            "tipo": "suma",
            "partes": ["factura.subtotal", "factura.iva"],
            "total": "factura.total",
        },
        {
            "clave": "total",
            "tipo": "iguales",
            "campos": ["cotizacion.total", "factura.total", "contrato.monto"],
        },
        {
            "clave": "rfc",
            "tipo": "iguales",
            "campos": ["constancia_fiscal.rfc", "contrato.rfc", "factura.rfc"],
        },
        {
            "clave": "proveedor",
            "tipo": "iguales",
            "campos": [
                "constancia_fiscal.proveedor",
                "contrato.proveedor",
                "cotizacion.proveedor",
                "factura.proveedor",
            ],
        },
        {
            "clave": "representante",
            "tipo": "iguales",
            "campos": ["identificacion.nombre", "contrato.representante"],
        },
        {
            "clave": "domicilio",
            "tipo": "iguales",
            "campos": ["constancia_fiscal.domicilio", "comprobante_domicilio.domicilio"],
        },
        {"clave": "identificacion-vigente", "tipo": "vigente", "campo": "identificacion.vigencia"},
        {"clave": "contrato-vigente", "tipo": "vigente", "campo": "contrato.fecha_fin"},
        {
            "clave": "cotizacion-vigente",
            "tipo": "vigente",
            "campo": "cotizacion.vigencia",
            "al": "factura.fecha",
        },
    ],
}
