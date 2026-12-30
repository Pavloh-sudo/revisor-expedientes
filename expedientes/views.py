from django.contrib import messages
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.vary import vary_on_headers

from ejemplos.generador import EJEMPLOS, generar

from .forms import AgregarForm, ExpedienteForm
from .lectura import PdfNoLegible, dibujar_pagina, ubicar
from .models import Documento, Expediente, TipoExpediente
from .tasks import procesar_documento


def _agregar(expediente, archivos):
    for archivo in archivos:
        documento = expediente.documentos.create(archivo=archivo, nombre=archivo.name[:200])
        transaction.on_commit(lambda pk=documento.pk: procesar_documento.delay(pk))


@require_GET
def lista(request):
    expedientes = Expediente.objects.con_avance().prefetch_related("documentos")
    return render(
        request,
        "expedientes/lista.html",
        {"expedientes": expedientes, "ejemplos": EJEMPLOS.values()},
    )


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
    expediente = get_object_or_404(Expediente.objects.select_related("tipo"), pk=pk)
    documentos = list(expediente.documentos.all())
    for d in documentos:
        d.expediente = expediente  # evita una consulta por documento
    if not documentos:
        raise Http404
    actual = _elegir(documentos, request.GET.get("doc")) or documentos[0]
    contexto = {
        "expediente": expediente,
        "documentos": documentos,
        "actual": actual,
        "en_proceso": any(d.en_proceso for d in documentos),
        **_panel(actual, request.GET),
    }
    plantilla = "_trabajo" if request.htmx else "detalle"
    return render(request, f"expedientes/{plantilla}.html", contexto)


def _elegir(objetos, pk):
    return next((o for o in objetos if str(o.pk) == pk), None)


def _panel(documento, parametros):
    if documento.estado != Documento.Estado.LISTO:
        return {}
    datos = {d.campo: d for d in documento.datos.all()}
    dato = _elegir(datos.values(), parametros.get("dato"))
    pagina = dato.pagina if dato else parametros.get("pagina", "1")
    pagina = int(pagina) if str(pagina).isdecimal() else 1
    pagina = min(max(pagina, 1), documento.paginas)
    campos = documento.definicion["campos"] if documento.definicion else []
    with documento.archivo.open("rb") as archivo:
        hoja = ubicar(archivo.read(), pagina, dato.texto_origen if dato else "")
    return {
        "filas": [{"campo": c, "dato": datos.get(c["clave"])} for c in campos],
        "por_revisar": sum(not d.comprobado for d in datos.values()),
        "sin_encontrar": len(campos) - len(datos),
        "dato": dato,
        "pagina": pagina,
        "hoja": hoja,
    }


@require_GET
def pagina_png(request, pk, numero):
    documento = get_object_or_404(Documento, pk=pk)
    try:
        with documento.archivo.open("rb") as archivo:
            imagen = dibujar_pagina(archivo.read(), numero)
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
