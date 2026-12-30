from collections import Counter

from django.contrib import messages
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.vary import vary_on_headers

from ejemplos.generador import EJEMPLOS, generar

from . import revision
from .comprobacion import sin_acentos
from .forms import AgregarForm, ExpedienteForm
from .lectura import PdfNoLegible, dibujar_pagina, ubicar
from .models import Decision, Documento, Expediente, Observacion, TipoExpediente
from .revision import DecisionNoValida
from .tasks import procesar_documento


def _agregar(expediente, archivos):
    for archivo in archivos:
        documento = expediente.documentos.create(archivo=archivo, nombre=archivo.name[:200])
        transaction.on_commit(lambda pk=documento.pk: procesar_documento.delay(pk))


@require_GET
@vary_on_headers("HX-Request")
def lista(request):
    todos = list(Expediente.objects.con_avance().prefetch_related("documentos"))
    busca, ver = request.GET.get("q", "").strip(), request.GET.get("ver", "")
    hallados = [e for e in todos if sin_acentos(busca) in sin_acentos(e.nombre)]
    cuantos = Counter(e.grupo for e in hallados)
    grupos = [
        {"clave": clave, "nombre": nombre, "cuantos": cuantos[clave]}
        for clave, nombre in Expediente.objects.all().GRUPOS.items()
        if cuantos[clave] or clave == ver
    ]
    contexto = {
        "expedientes": [e for e in hallados if ver in ("", e.grupo)],
        "hay": bool(todos),
        "total": len(hallados),
        "grupos": grupos,
        "ver": ver,
        "busca": busca,
        "en_proceso": any(e.grupo == "leyendo" for e in todos),
        "ejemplos": EJEMPLOS.values(),
    }
    plantilla = "_lista" if request.htmx else "lista"
    return render(request, f"expedientes/{plantilla}.html", contexto)


def nuevo(request):
    form = ExpedienteForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            expediente = Expediente.objects.create(
                nombre=form.cleaned_data["nombre"], tipo=form.cleaned_data["tipo"]
            )
            _agregar(expediente, form.cleaned_data["archivos"])
        return redirect(expediente)
    return render(
        request,
        "expedientes/nuevo.html",
        {"form": form, "ejemplos": EJEMPLOS.values()},
        status=422 if form.errors else 200,
    )


@require_POST
def crear_ejemplo(request, clave):
    if clave not in EJEMPLOS:
        raise Http404
    ejemplo = EJEMPLOS[clave]
    archivos = [ContentFile(pdf, name=nombre) for nombre, pdf in generar(ejemplo).items()]
    with transaction.atomic():
        tipo = TipoExpediente.objects.get(clave="alta-proveedor")
        expediente = Expediente.objects.create(nombre=ejemplo.nombre, tipo=tipo)
        _agregar(expediente, archivos)
    return redirect(expediente)


@require_POST
def agregar(request, pk):
    expediente = get_object_or_404(Expediente, pk=pk)
    form = AgregarForm(request.POST, request.FILES)
    if form.is_valid():
        with transaction.atomic():
            _agregar(expediente, form.cleaned_data["archivos"])
    else:
        for error in form.errors["archivos"]:
            messages.error(request, error)
    return redirect(expediente)


# La misma dirección devuelve la página completa o solo una parte.
@require_GET
@vary_on_headers("HX-Request")
def detalle(request, pk):
    """Con `doc` muestra los datos de un documento; sin él, la revisión del expediente."""
    expediente = get_object_or_404(Expediente.objects.select_related("tipo"), pk=pk)
    documentos = list(expediente.documentos.prefetch_related("datos"))
    if not documentos:
        raise Http404
    for d in documentos:
        d.expediente = expediente  # evita una consulta por documento
    observaciones = list(expediente.observaciones.prefetch_related("decisiones"))
    actual = _elegir(documentos, request.GET.get("doc"))
    contexto = {
        "expediente": expediente,
        "documentos": documentos,
        "actual": actual,
        "en_proceso": any(d.en_proceso for d in documentos),
        "listos": sum(not d.en_proceso for d in documentos),
        "pendientes": [o for o in observaciones if o.pendiente],
        "confirmadas": [o for o in observaciones if o.confirmada],
        "resueltas": [o for o in observaciones if not o.pendiente and o.decisiones.all()],
        "quien": request.session.get("quien", ""),
    }
    panel = _panel_documento if actual else _panel_revision
    contexto["dudosos"] = {f["documento"] for o in contexto["pendientes"] for f in o.origenes}
    contexto |= panel(contexto, request.GET)
    # Lo que se está leyendo: todo el expediente o solo el documento elegido.
    contexto["leyendo"] = documentos if contexto["en_proceso"] else []
    if actual:
        contexto["leyendo"] = [actual] if actual.en_proceso else []
    plantilla = "_trabajo" if request.htmx else "detalle"
    respuesta = render(request, f"expedientes/{plantilla}.html", contexto)
    if request.htmx.trigger == "trabajo" and not contexto["leyendo"]:
        respuesta["HX-Reswap"] = "outerHTML transition:true"  # terminó: ahora sí con fundido
    return respuesta


def _elegir(objetos, pk):
    return next((o for o in objetos if str(o.pk) == pk), None)


def _panel_revision(contexto, parametros):
    if contexto["en_proceso"]:
        return {}
    por_pk = {d.pk: d for d in contexto["documentos"]}
    for o in contexto["pendientes"]:
        o.fuentes = [_fuente(por_pk[f["documento"]], f["campo"]) for f in o.origenes]
    elegida = _elegir(contexto["pendientes"], parametros.get("obs"))
    elegida = elegida or next(iter(contexto["pendientes"]), None)
    datos = [f["dato"] for f in elegida.fuentes if f["dato"]] if elegida else []
    dato = _elegir(datos, parametros.get("dato")) or next(iter(datos), None)
    if dato:
        visor = armar_visor(por_pk[dato.documento_id], dato)
    else:
        legible = next((d for d in contexto["documentos"] if d.paginas), None)
        visor = armar_visor(legible) if legible and not elegida else {}
    return {"elegida": elegida, **visor}


def _fuente(documento, clave):
    campo = next((c for c in documento.definicion["campos"] if c["clave"] == clave), None)
    dato = next((d for d in documento.datos.all() if d.campo == clave), None)
    return {"documento": documento, "campo": campo, "dato": dato}


def _panel_documento(contexto, parametros):
    documento = contexto["actual"]
    if documento.estado != Documento.Estado.LISTO:
        return {}
    datos = {d.campo: d for d in documento.datos.all()}
    dato = _elegir(datos.values(), parametros.get("dato"))
    campos = documento.definicion["campos"] if documento.definicion else []
    return {
        "filas": [{"campo": c, "dato": datos.get(c["clave"])} for c in campos],
        "por_revisar": sum(not d.comprobado for d in datos.values()),
        "sin_encontrar": len(campos) - len(datos),
        **armar_visor(documento, dato, parametros.get("pagina", "")),
    }


def armar_visor(documento, dato=None, pagina=""):
    numero = dato.pagina if dato else int(pagina) if pagina.isdecimal() else 1
    numero = min(max(numero, 1), documento.paginas)
    with documento.archivo.open("rb") as archivo:
        hoja = ubicar(archivo.read(), numero, dato.texto_origen if dato else "")
    return {"visto": documento, "dato": dato, "pagina": numero, "hoja": hoja}


HECHO = {
    Decision.Accion.ACEPTAR: "Confirmaste el problema.",
    Decision.Accion.DESCARTAR: "Descartaste la observación.",
    Decision.Accion.CORREGIR: "Corregiste el dato y se revisó otra vez.",
    Decision.Accion.REABRIR: "La observación volvió a la lista.",
}


def _decidir(request, pk, nombre, accion):
    observacion = get_object_or_404(Observacion.objects.select_related("expediente"), pk=pk)
    quien = " ".join(request.POST.get("quien", "").split())[:80] or request.session.get("quien", "")
    destino = observacion.expediente.get_absolute_url()
    try:
        accion(quien)
    except DecisionNoValida as e:
        messages.error(request, str(e))
        destino += f"?obs={pk}"
    else:
        request.session["quien"] = quien
        # La etiqueta lleva la observación que el aviso ofrece deshacer.
        deshacer = "" if nombre == Decision.Accion.REABRIR else str(pk)
        messages.success(request, HECHO[nombre], extra_tags=deshacer)
    return redirect(destino)


@require_POST
def decidir_observacion(request, pk):
    accion, nota = request.POST.get("accion", ""), request.POST.get("nota", "").strip()
    return _decidir(request, pk, accion, lambda quien: revision.decidir(pk, accion, quien, nota))


@require_POST
def corregir_observacion(request, pk):
    documento = request.POST.get("documento", "")
    origen = {
        "documento": int(documento) if documento.isdecimal() else 0,
        "campo": request.POST.get("campo", ""),
    }
    valor = request.POST.get("valor", "")
    return _decidir(
        request,
        pk,
        Decision.Accion.CORREGIR,
        lambda quien: revision.corregir(pk, origen, valor, quien),
    )


@require_GET
def pagina_png(request, pk, numero):
    documento = get_object_or_404(Documento, pk=pk)
    escala = 0.5 if "chica" in request.GET else 2
    try:
        with documento.archivo.open("rb") as archivo:
            imagen = dibujar_pagina(archivo.read(), numero, escala)
    except PdfNoLegible as e:
        raise Http404 from e
    return HttpResponse(
        imagen, content_type="image/png", headers={"Cache-Control": "private, max-age=3600"}
    )


@require_POST
def reintentar(request, pk):
    with transaction.atomic():
        documento = get_object_or_404(
            Documento.objects.select_for_update(of=("self",)).select_related("expediente"), pk=pk
        )
        if documento.se_puede_reintentar:
            documento.marcar(Documento.Estado.PENDIENTE)
            transaction.on_commit(lambda: procesar_documento.delay(pk))
    return redirect(f"{documento.expediente.get_absolute_url()}?doc={pk}")


def _borrar_archivos(documentos):
    archivos = [d.archivo for d in documentos]
    transaction.on_commit(lambda: [a.storage.delete(a.name) for a in archivos])


@require_POST
@transaction.atomic
def eliminar(request, pk):
    expediente = get_object_or_404(Expediente.objects.select_for_update(), pk=pk)
    _borrar_archivos(expediente.documentos.all())
    expediente.delete()
    messages.success(request, f"Eliminaste «{expediente.nombre}».")
    return redirect("lista")


@require_POST
@transaction.atomic
def quitar(request, pk):
    documento = get_object_or_404(Documento, pk=pk)
    expediente = Expediente.objects.select_for_update().get(pk=documento.expediente_id)
    if expediente.documentos.count() == 1:
        messages.error(request, "Es el único documento. Agrega otro antes de quitarlo.")
        return redirect(f"{expediente.get_absolute_url()}?doc={pk}")
    _borrar_archivos([documento])
    documento.delete()
    revision.revisar(expediente.pk)
    messages.success(request, f"Quitaste {documento.nombre}.")
    return redirect(expediente)
