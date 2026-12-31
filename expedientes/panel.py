"""Qué tan bien funciona y cuánto cuesta: aciertos y consumo."""

from datetime import timedelta

from django.conf import settings
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from django.views.decorators.vary import vary_on_headers

from .medicion import resumir
from .models import Medicion
from .registro import gastado_hoy

FORMATOS = {"conocido": "Formato conocido", "otro": "Formato nuevo", "todos": "Todos a la vez"}
MOTIVOS = {
    "extraer": "Leer documentos",
    "indexar": "Preparar la búsqueda",
    "buscar": "Buscar páginas",
    "preguntar": "Responder preguntas",
}
DIAS = 14


@require_GET
@vary_on_headers("HX-Request")
def aciertos(request):
    mediciones = list(Medicion.objects.all()[:8])
    actual = next((m for m in mediciones if m.terminada or m.corriendo), None)
    contexto = {"medicion": actual}
    if actual:
        version = (
            f"{actual.pk}.{len(actual.lecturas)}.{len(actual.respuestas)}.{actual.corriendo:d}"
        )
        vista = request.GET.get("vista", "")
        if vista == version:
            return HttpResponse(status=204)
        contexto |= {
            "version": version,
            "tiras": _tiras(actual, _vistos(vista, actual)),
            "fallas": _fallas(actual),
            "resumen": resumir(actual),
            "faltan": actual.por_leer + actual.por_preguntar
            - len(actual.lecturas) - len(actual.respuestas),
            "anteriores": [
                {"medicion": m, **resumir(m)} for m in mediciones if m.terminada and m != actual
            ],
        }  # fmt: skip
    plantilla = "_aciertos" if request.htmx else "aciertos"
    return render(request, f"panel/{plantilla}.html", contexto)


def _vistos(vista, medicion):
    """Cuántas lecturas y respuestas ya estaban en pantalla, para animar solo las nuevas."""
    partes = vista.split(".")
    if len(partes) != 4 or partes[0] != str(medicion.pk):
        return None
    return [int(p) if p.isdecimal() else 0 for p in partes[1:3]]


def _tiras(medicion, vistos):
    """Cada medida es una fila de casillas: una por caso, para que se vea cada falla."""
    antes_l, antes_r = vistos or (0, 0)
    lecturas = [(x, i >= antes_l) for i, x in enumerate(medicion.lecturas)]
    respuestas = [(x, i >= antes_r) for i, x in enumerate(medicion.respuestas)]
    return [
        _tira(
            "Datos bien leídos",
            "Uno por cada dato que se pide de cada documento.",
            [(x["formato"], nuevo, x["correctos"], x["datos"]) for x, nuevo in lecturas],
        ),
        _tira(
            "Errores detectados",
            "Los que se sembraron en los expedientes, como un RFC distinto.",
            [(x["formato"], nuevo, x["detectados"], x["errores"]) for x, nuevo in lecturas],
        ),
        _tira(
            "Respuestas correctas",
            "Dice lo que debía. Si el dato no está, lo correcto es decir que no lo encontró.",
            [(x["formato"], nuevo, int(x["correcta"]), 1) for x, nuevo in respuestas],
        ),
        _tira(
            "Citas en el lugar correcto",
            "De las respuestas correctas, las que abren la página u observación esperada.",
            [
                (x["formato"], nuevo, int(x["cita"]), 1)
                for x, nuevo in respuestas
                if x["cita"] is not None
            ],
        ),
    ]


def _tira(nombre, que_es, renglones):
    grupos = []
    for clave, formato in FORMATOS.items():
        propios = [r for r in renglones if r[0] == clave and r[3]]
        casillas = [
            {"bien": n < bien, "nueva": nueva} for _, nueva, bien, total in propios
            for n in range(total)
        ]  # fmt: skip
        if casillas:
            grupos.append(
                {
                    "nombre": formato,
                    "casillas": casillas,
                    "bien": sum(c["bien"] for c in casillas),
                }
            )
    bien, total = sum(g["bien"] for g in grupos), sum(len(g["casillas"]) for g in grupos)
    return {"nombre": nombre, "que_es": que_es, "grupos": grupos, "bien": bien, "total": total}


def _fallas(medicion):
    """Todo lo que salió mal, con lo que se esperaba."""
    fallas = []
    for x in medicion.lecturas:
        for f in x["fallas"]:
            aviso = "Pasó sin aviso" if f["sin_aviso"] else "Quedó por revisar"
            fallas.append({**f, "donde": x["expediente"], "tipo": aviso, "grave": f["sin_aviso"]})
        for titulo in x["no_detectados"]:
            fallas.append(
                {
                    "que": titulo,
                    "donde": x["expediente"],
                    "tipo": "Error no detectado",
                    "grave": True,
                }
            )
        for titulo in x["falsas"]:
            fallas.append({"que": titulo, "donde": x["expediente"], "tipo": "Falsa alarma"})
    for x in medicion.respuestas:
        if x["correcta"] and x["cita"] is not False:
            continue
        tipo = "Cita en otro lugar" if x["correcta"] else "Respuesta incorrecta"
        dijo = x["error"] or x["respuesta"] or "No lo encontré"
        fallas.append(
            {
                "que": x["pregunta"],
                "donde": x["expediente"],
                "tipo": tipo,
                "obtuvo": dijo,
                "grave": not x["correcta"] and bool(x["respuesta"]),
            }
        )
    return sorted(fallas, key=lambda f: not f.get("grave"))


@require_GET
def consumo(request):
    llamadas = request.user.llamadas.all()
    hoy = timezone.localdate()
    desde = hoy - timedelta(days=DIAS - 1)
    por_dia = {
        r["dia"]: r
        for r in llamadas.order_by()
        .annotate(dia=TruncDate("creada"))
        .filter(dia__gte=desde)
        .values("dia")
        .annotate(costo=Sum("costo_estimado"), veces=Count("pk"))
    }
    vacio = {"costo": 0, "veces": 0}
    dias = [
        {"dia": d, **{k: por_dia.get(d, vacio)[k] for k in vacio}}
        for d in (desde + timedelta(days=n) for n in range(DIAS))
    ]
    mayor = max(d["costo"] for d in dias)
    for d in dias:
        d["alto"] = float(d["costo"] / mayor * 100) if mayor else 0
    motivos = list(
        llamadas.order_by()
        .values("motivo")
        .annotate(
            veces=Count("pk"),
            entrada=Sum("tokens_entrada"),
            salida=Sum("tokens_salida"),
            costo=Sum("costo_estimado"),
            ms=Avg("duracion_ms"),
            errores=Count("pk", filter=~Q(error="")),
        )
        .order_by("-costo", "motivo")
    )
    total = sum(m["costo"] for m in motivos)
    for m in motivos:
        m["nombre"] = MOTIVOS.get(m["motivo"], m["motivo"])
        m["parte"] = float(m["costo"] / total * 100) if total else 0
        m["segundos"] = m["ms"] / 1000
    gastado, limite = gastado_hoy(), settings.LIMITE_DIARIO_USD
    contexto = {
        "dias": dias,
        "mayor": mayor,
        "motivos": motivos,
        "total": total,
        "veces": sum(m["veces"] for m in motivos),
        "gastado": gastado,
        "limite": limite,
        "usado": min(float(gastado / limite * 100), 100) if limite else 100,
        "errores": llamadas.exclude(error="")[:5],
        "nombres": MOTIVOS,
    }
    return render(request, "panel/consumo.html", contexto)
