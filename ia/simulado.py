"""Motor sin IA. Solo entiende los documentos de `ejemplos/`: sirve para la demo y las pruebas."""

import hashlib
import json
import math
import re

from expedientes.comprobacion import fechas, importes, sin_acentos

from .base import DIMENSIONES, CampoLeido, Lectura, Llamada, Respuesta, Turno, Vectores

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
    modelo = modelo_vectores = "simulado"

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
        return Respuesta(Lectura(tipo=tipo, campos=campos))

    @staticmethod
    def _valor(formato, texto):
        if formato == "dinero":
            return str(next(iter(importes(texto)), texto))
        if formato == "fecha":
            return next((f.isoformat() for f in fechas(texto)), texto)
        return " ".join(texto.split())

    def vectorizar_paginas(self, paginas):
        return Vectores([_vector(f"{titulo} {texto}") for titulo, texto in paginas])

    def vectorizar_consulta(self, texto):
        return Vectores([_vector(texto)])

    def conversar(self, instrucciones, historial, herramientas):
        """Busca una vez y contesta con el renglón que más palabras comparte con la pregunta."""
        pregunta = json.loads(historial[0]["texto"])["pregunta"]
        resultados = [e for e in historial if e["tipo"] == "resultado"]
        if not resultados:
            revisar = re.search(r"falta|coincid|observaci|problema|error", sin_acentos(pregunta))
            if "excel" in sin_acentos(pregunta) or "reporte" in sin_acentos(pregunta):
                return Turno([Llamada("1", "proponer_reporte", {})])
            if revisar:
                return Turno([Llamada("1", "listar_observaciones", {})])
            return Turno([Llamada("1", "buscar_en_documentos", {"texto": pregunta})])
        ultimo = resultados[-1]
        hallados = [] if ultimo["error"] else json.loads(ultimo["contenido"])["resultados"]
        if ultimo["llamada"].nombre == "proponer_reporte":
            frases = [_frase(h["fuente"], h["texto"]) for h in hallados]
        elif ultimo["llamada"].nombre == "listar_observaciones":
            elegidos = [h for h in hallados if "estado" in h][:3] or hallados[:1]
            frases = [_frase(h["fuente"], h["texto"].replace("\n", "; ")) for h in elegidos]
        else:
            renglones = [
                (len(_raices(pregunta) & _raices(r)), h["fuente"], r.strip())
                for h in hallados
                for r in re.split(r"\n|(?<=\.) ", h["texto"])
            ]
            puntos, fuente, renglon = max(renglones, key=lambda r: r[0], default=(0, "", ""))
            frases = [_frase(fuente, renglon)] if puntos > 1 else []
        return Turno([Llamada("2", "responder", {"frases": frases})])


def _frase(fuente, texto):
    return {"texto": texto, "citas": [{"fuente": fuente, "texto": texto}]}


def _raices(texto):
    """Primeras letras de cada palabra larga: «termina» y «terminación» cuentan igual."""
    return {p[:5] for p in re.findall(r"\w{4,}", sin_acentos(texto))}


def _vector(texto):
    """Cuenta raíces en casillas fijas. No entiende significado, pero ordena por parecido."""
    vector = [0.0] * DIMENSIONES
    for raiz in _raices(texto) or {""}:
        casilla = int.from_bytes(hashlib.sha256(raiz.encode()).digest()[:4]) % DIMENSIONES
        vector[casilla] += 1.0
    largo = math.sqrt(sum(v * v for v in vector))
    return [v / largo for v in vector]
