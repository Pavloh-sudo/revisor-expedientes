"""Reporte en Excel. Primero se dice qué incluye; se genera cuando la persona lo descarga."""

import io
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation

from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Expediente, Observacion

GRUPOS = Expediente.objects.all().GRUPOS
TIPO_EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DINERO, FECHA, HORA = '"$"#,##0.00', "dd/mm/yyyy", "dd/mm/yyyy hh:mm"


def elegir(cuenta, ver="", expediente=None):
    """Los expedientes que entran: uno, los de un grupo o todos."""
    propios = Expediente.objects.de(cuenta).con_avance()
    if expediente:
        propios = propios.filter(pk=expediente)
    return [e for e in propios if ver in ("", e.grupo)]


def describir(expedientes):
    grupos = Counter(e.grupo for e in expedientes)
    return {
        "expedientes": expedientes,
        "grupos": [(GRUPOS[g], grupos[g]) for g in GRUPOS if grupos[g]],
        "observaciones": sum((e.pendientes or 0) + (e.confirmadas or 0) for e in expedientes),
        "documentos": sum(e.total for e in expedientes),
    }


def propuesta(cuenta, datos):
    """Lo que propuso el agente, con lo que hay ahora en la cuenta."""
    ver, expediente = datos.get("ver", ""), datos.get("expediente")
    consulta = f"expediente={expediente}" if expediente else f"ver={ver}"
    return {"consulta": consulta, **describir(elegir(cuenta, ver, expediente))}


def _pedido(request):
    ver, pk = request.GET.get("ver", ""), request.GET.get("expediente", "")
    if ver not in ("", *GRUPOS) or (pk and not pk.isdecimal()):
        raise Http404
    return ver, int(pk) if pk else None


@require_GET
def ver(request):
    grupo, expediente = _pedido(request)
    todos = elegir(request.user)
    cuantos = Counter(e.grupo for e in todos)
    contexto = {
        "ver": grupo,
        "total": len(todos),
        "opciones": [(g, nombre, cuantos[g]) for g, nombre in GRUPOS.items() if cuantos[g]],
        "reporte": propuesta(request.user, {"ver": grupo, "expediente": expediente}),
    }
    return render(request, "expedientes/reporte.html", contexto)


@require_GET
def descargar(request):
    grupo, expediente = _pedido(request)
    expedientes = elegir(request.user, grupo, expediente)
    if not expedientes:
        raise Http404
    nombre = f"expedientes-{timezone.localdate():%Y-%m-%d}.xlsx"
    return HttpResponse(
        generar(expedientes),
        content_type=TIPO_EXCEL,
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


# --- Libro ----------------------------------------------------------------


def _valor(texto, formato):
    """Cantidades y fechas como valores de Excel, para poder sumarlas y ordenarlas."""
    try:
        if formato == "dinero":
            return Decimal(texto)
        if formato == "fecha":
            return date.fromisoformat(texto)
    except (InvalidOperation, ValueError):
        pass
    return texto


def _hora(momento):
    return timezone.localtime(momento).replace(tzinfo=None)


def _escribir(celda, valor):
    if not isinstance(valor, str):
        celda.value = valor
        if isinstance(valor, Decimal):
            celda.number_format = DINERO
        elif hasattr(valor, "hour"):
            celda.number_format = HORA
        elif isinstance(valor, date):
            celda.number_format = FECHA
        return
    celda.value = ILLEGAL_CHARACTERS_RE.sub("", valor)
    # El texto viene de un PDF ajeno: «=...» se guarda como texto, nunca como fórmula.
    celda.data_type = "s"
    if valor[:1] in "=+-@\t":
        celda.quotePrefix = True


def _hoja(libro, nombre, columnas, renglones):
    hoja = libro.create_sheet(nombre)
    for n, (titulo, ancho) in enumerate(columnas, 1):
        celda = hoja.cell(1, n, titulo)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="0B5F7D")
        hoja.column_dimensions[get_column_letter(n)].width = ancho
    for fila, renglon in enumerate(renglones, 2):
        for n, valor in enumerate(renglon, 1):
            celda = hoja.cell(fila, n)
            _escribir(celda, valor)
            celda.alignment = Alignment(vertical="top", wrap_text=columnas[n - 1][1] >= 40)
    hoja.freeze_panes = "B2"
    hoja.auto_filter.ref = hoja.dimensions


def generar(expedientes):
    """Tres hojas: el estado de cada expediente, sus observaciones y sus datos."""
    libro = Workbook()
    libro.remove(libro.active)
    _hoja(
        libro,
        "Expedientes",
        [("Expediente", 42), ("Tipo", 20), ("Estado", 18), ("Documentos", 13),
         ("Por resolver", 14), ("Problemas confirmados", 24), ("Creado", 18)],
        [
            (e.nombre, e.tipo.nombre, GRUPOS[e.grupo], e.total, e.pendientes or 0,
             e.confirmadas or 0, _hora(e.creado))
            for e in expedientes
        ],
    )  # fmt: skip
    _hoja(
        libro,
        "Observaciones",
        [("Expediente", 42), ("Observación", 40), ("Detalle", 60), ("Gravedad", 15),
         ("Estado", 14), ("Decidió", 22), ("Cuándo", 18), ("Motivo", 40)],
        _observaciones(expedientes),
    )  # fmt: skip
    _hoja(
        libro,
        "Datos",
        [("Expediente", 42), ("Documento", 26), ("Dato", 22), ("Valor", 44), ("Página", 10),
         ("Revisión", 20), ("Corregido por", 20)],
        _datos(expedientes),
    )  # fmt: skip
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _observaciones(expedientes):
    nombres = {e.pk: e.nombre for e in expedientes}
    halladas = Observacion.objects.filter(expediente__in=nombres).prefetch_related("decisiones")
    for o in halladas.order_by("expediente", "gravedad", "pk"):
        decisiones = list(o.decisiones.all())
        if not o.vigente and not decisiones:
            continue
        ultima = decisiones[-1] if decisiones else None
        yield (
            nombres[o.expediente_id], o.titulo, o.detalle, o.get_gravedad_display(),
            o.get_estado_display(), ultima.quien if ultima else "",
            _hora(ultima.creada) if ultima else None, ultima.nota if ultima else "",
        )  # fmt: skip


def _datos(expedientes):
    for e in expedientes:
        for d in e.documentos.prefetch_related("datos"):
            d.expediente = e
            campos = {c["clave"]: c for c in (d.definicion or {}).get("campos", [])}
            for dato in d.datos.all():
                campo = campos.get(dato.campo, {"nombre": dato.campo, "formato": "texto"})
                yield (
                    e.nombre, d.nombre_tipo, campo["nombre"], _valor(dato.valor, campo["formato"]),
                    dato.pagina, "Comprobado" if dato.comprobado else "Por revisar",
                    dato.corregido_por,
                )  # fmt: skip
