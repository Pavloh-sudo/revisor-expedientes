"""Pantalla para preguntar, sobre un expediente o sobre todos."""

from types import SimpleNamespace

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST
from django.views.decorators.vary import vary_on_headers

from .cuentas import LimiteDeInvitado, revisar_limite
from .models import Documento, Expediente, Fragmento, Pregunta
from .reporte import propuesta
from .tasks import responder_pregunta
from .views import armar_visor

MAX_PREGUNTAS = 20
MAX_HOJAS = 40
SUGERENCIAS = {
    True: [
        "¿Qué falta o no coincide?",
        "¿Cuándo termina el contrato?",
        "¿Qué pasa si alguien quiere terminarlo antes?",
    ],
    False: [
        "¿Qué expedientes tienen algo por resolver?",
        "¿Qué contratos permiten terminar antes?",
        "¿Quién representa a cada proveedor?",
        "Prepara un Excel con los que faltan por resolver",
    ],
}


def _direccion(expediente):
    return (
        reverse("preguntar", args=[expediente.pk]) if expediente else reverse("preguntar_a_todos")
    )


@require_http_methods(["GET", "POST"])
@vary_on_headers("HX-Request")
def preguntar(request, pk=None):
    expediente = get_object_or_404(Expediente.objects.de(request.user), pk=pk) if pk else None
    if request.method == "POST":
        texto = " ".join(request.POST.get("texto", "").split())[:500]
        if texto:
            pregunta = Pregunta(dueno=request.user, expediente=expediente, texto=texto)
            try:
                revisar_limite(request.user)
            except LimiteDeInvitado as e:
                pregunta.estado, pregunta.error = Pregunta.Estado.ERROR, str(e)
            pregunta.save()
            if pregunta.pensando:
                transaction.on_commit(lambda: responder_pregunta.delay(pregunta.pk))
        if not request.htmx:
            return redirect(_direccion(expediente))
    contexto = _contexto(request.user, expediente, request.GET.get("cita", ""))
    vista = request.GET.get("vista")
    if vista and vista == contexto["version"]:
        return HttpResponse(status=204)  # nada nuevo: la animación sigue sin cortes
    contexto["recien"] = bool(vista)
    plantilla = "_charla" if request.htmx else "preguntar"
    respuesta = render(request, f"expedientes/{plantilla}.html", contexto)
    if vista and not contexto["pensando"]:
        respuesta["HX-Reswap"] = "outerHTML transition:true"  # la página citada pasa al frente
    return respuesta


@require_POST
def borrar(request, pk=None):
    expediente = get_object_or_404(Expediente.objects.de(request.user), pk=pk) if pk else None
    request.user.preguntas.filter(expediente=expediente).delete()
    return redirect(_direccion(expediente))


def _contexto(cuenta, expediente, pedida):
    recientes = cuenta.preguntas.filter(expediente=expediente).prefetch_related("llamadas")
    preguntas = list(recientes.order_by("-pk")[:MAX_PREGUNTAS])[::-1]
    documentos = Documento.objects.filter(expediente__dueno=cuenta)
    documentos = documentos.select_related("expediente__tipo")
    if expediente:
        documentos = documentos.filter(expediente=expediente)
    documentos = {d.pk: d for d in documentos}
    ultima = preguntas[-1] if preguntas else None
    pensando = any(p.pensando for p in preguntas)
    citas = [c for p in preguntas for c in _preparar_citas(p, documentos)]
    for p in preguntas:
        p.reporte = propuesta(cuenta, p.propuesta) if p.propuesta else None
    elegida = next((c for c in citas if c["clave"] == pedida), None)
    if not elegida and ultima and not pensando:
        de_la_ultima = [c for c in citas if c["pregunta"] == ultima.pk]
        elegida = next((c for c in de_la_ultima if c.get("abre_pagina")), None)
    contexto = {
        "expediente": expediente,
        "direccion": _direccion(expediente),
        "preguntas": preguntas,
        "ultima": ultima,
        "pensando": pensando,
        "version": "-".join(
            f"{p.pk}.{p.estado}.{len(p.pasos)}.{p.detenida:d}" for p in preguntas[-3:]
        ),
        "leyendo": sum(d.en_proceso for d in documentos.values()),
        "sugerencias": SUGERENCIAS[bool(expediente)],
    }
    if elegida and elegida.get("abre_pagina"):
        elegida["elegida"] = True
        dato = SimpleNamespace(pagina=elegida["pagina"], texto_origen=elegida["texto"])
        return contexto | armar_visor(documentos[elegida["documento"]], dato)
    return contexto | {"hojas": _hojas(documentos, ultima, pensando)}


def _preparar_citas(pregunta, documentos):
    """A cada cita guardada le agrega cómo abrirla, si lo que cita sigue ahí."""
    for i, frase in enumerate(pregunta.frases):
        for j, cita in enumerate(frase["citas"]):
            documento = documentos.get(cita.get("documento"))
            de = f"{documento.expediente}: " if documento and not pregunta.expediente_id else ""
            cita |= {
                "clave": f"{pregunta.pk}.{i}.{j}",
                "pregunta": pregunta.pk,
                "ayuda": f"{de}«{cita['texto']}»",
            }
            if cita["tipo"] == "pagina":
                cita["abre_pagina"] = bool(documento and cita["pagina"] <= (documento.paginas or 0))
            elif cita["tipo"] == "dato":
                cita["enlace"] = documento and (
                    f"{documento.expediente.get_absolute_url()}?doc={documento.pk}&dato={cita['dato']}"
                )
            elif cita["tipo"] == "reporte":
                cita["enlace"] = None  # la tarjeta de abajo ya lo ofrece
            else:
                destino = reverse("expediente", args=[cita["expediente"]])
                obs = cita.get("observacion")
                cita["enlace"] = f"{destino}?obs={obs}" if obs else destino
            yield cita


def _hojas(documentos, pregunta, pensando):
    """Todas las páginas en la mesa, con las que ya consultó el agente."""
    pasos = pregunta.pasos if pregunta else []
    vistas = {tuple(hoja) for paso in pasos for hoja in paso["paginas"]}
    ahora = {tuple(hoja) for hoja in pasos[-1]["paginas"]} if pensando and pasos else set()
    paginas = (
        Fragmento.objects.filter(documento__in=documentos, documento__estado=Documento.Estado.LISTO)
        .order_by("documento__expediente", "documento", "pagina")
        .values_list("documento", "pagina")
    )
    todas = list(paginas)
    caben = vistas | set(todas[: max(MAX_HOJAS - len(vistas), 0)])
    return [
        {
            "documento": documentos[pk],
            "pagina": pagina,
            "vista": (pk, pagina) in vistas,
            "ahora": (pk, pagina) in ahora,
        }
        for pk, pagina in todas
        if (pk, pagina) in caben
    ]
