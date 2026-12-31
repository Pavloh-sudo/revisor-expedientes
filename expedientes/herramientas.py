"""Lo que el agente puede hacer: solo leer. Todo lo que devuelve lleva una fuente citable."""

from dataclasses import dataclass

from django.db.models import Q

from .busqueda import buscar
from .models import Expediente, Observacion
from .reporte import elegir
from .templatetags.formato import como

MAX_FILAS = 100


def _esquema(nombre, descripcion, obligatorios=(), **propiedades):
    return {
        "name": nombre,
        "description": descripcion,
        "parameters": {
            "type": "object",
            "properties": propiedades,
            "required": list(obligatorios),
        },
    }


_TEXTO = {"type": "string"}
_EXPEDIENTE = {
    "type": "integer",
    "description": "Número del expediente, tomado de listar_expedientes.",
}
BUSCAR = (
    "buscar_en_documentos",
    "Busca páginas por significado y por palabras. Sirve para cláusulas, conceptos y condiciones.",
)
DATOS = (
    "ver_datos",
    "Datos ya leídos de cada documento: importes, fechas, RFC, nombres, folios y domicilios.",
)
OBSERVACIONES = (
    "listar_observaciones",
    "Qué falta o no coincide, y qué decidió una persona.",
)
EXPEDIENTES = (
    "listar_expedientes",
    "Todos los expedientes con su número, avance y observaciones por resolver.",
)
REPORTE = (
    "proponer_reporte",
    "Prepara un Excel con expedientes, observaciones y datos. No lo genera: la persona decide.",
)
CUALES = {
    "type": "string",
    "enum": ["todos", "resolver", "problema", "listo", "error"],
    "description": "todos, por resolver, con problemas confirmados, sin pendientes o con error.",
}


def esquemas(un_expediente):
    """En el chat de un expediente, el modelo ni siquiera puede pedir otro."""
    donde = {} if un_expediente else {"expediente": _EXPEDIENTE}
    pide = () if un_expediente else ("expediente",)
    propias = [
        _esquema(*BUSCAR, ("texto",), texto=_TEXTO, **donde),
        _esquema(*DATOS, pide, **donde),
        _esquema(*OBSERVACIONES, **donde),  # sin expediente, las de todos
        _esquema(*REPORTE, **({} if un_expediente else {"cuales": CUALES})),
    ]
    return propias if un_expediente else [_esquema(*EXPEDIENTES), *propias]


def _contar(n, uno, varios):
    return f"{n} {uno if n == 1 else varios}"


@dataclass
class Fuente:
    """`cita` es lo que se guarda para abrirla; `texto`, contra lo que se comprueba."""

    cita: dict
    texto: str


class ArgumentoNoValido(Exception):
    """El mensaje se le devuelve al modelo para que corrija."""


class Herramientas:
    def __init__(self, pregunta, anotar):
        self.pregunta = pregunta
        self.alcance = pregunta.expediente
        # Lo decide el código: el modelo no puede pedir expedientes de otra cuenta.
        self.permitidos = Expediente.objects.de(pregunta.dueno_id)
        self.anotar = anotar  # anotar(acción, páginas): lo que ve la persona
        self.fuentes = {}
        self.propuesta = None
        self._claves = {}

    def usar(self, nombre, argumentos):
        funciones = {
            "buscar_en_documentos": self.buscar_en_documentos,
            "ver_datos": self.ver_datos,
            "listar_observaciones": self.listar_observaciones,
            "proponer_reporte": self.proponer_reporte,
        }
        if not self.alcance:
            funciones["listar_expedientes"] = self.listar_expedientes
        if nombre not in funciones:
            raise ArgumentoNoValido("Esa herramienta no existe.")
        return funciones[nombre](argumentos)

    def _fuente(self, texto, **cita):
        clave = tuple(v for k, v in sorted(cita.items()) if k != "nombre")
        if clave not in self._claves:
            self._claves[clave] = f"F{len(self.fuentes) + 1}"
            self.fuentes[self._claves[clave]] = Fuente(cita, texto)
        return self._claves[clave]

    def _pagina(self, documento, numero, texto):
        nombre = f"{documento.nombre_tipo if documento.tipo else documento.nombre}, p. {numero}"
        return self._fuente(
            texto, tipo="pagina", documento=documento.pk, pagina=numero, nombre=nombre
        )

    def _expediente(self, argumentos, obligatorio=True):
        if self.alcance:
            return self.alcance  # lo decide el código, pida lo que pida el modelo
        numero = argumentos.get("expediente")
        if numero is None and not obligatorio:
            return None
        hallado = isinstance(numero, int) and self.permitidos.filter(pk=numero).first()
        if not hallado:
            raise ArgumentoNoValido("Ese expediente no existe. Usa listar_expedientes.")
        return hallado

    def buscar_en_documentos(self, argumentos):
        texto = str(argumentos.get("texto") or "").strip()[:300]
        if not texto:
            raise ArgumentoNoValido("Falta el texto que se busca.")
        expediente = self._expediente(argumentos, obligatorio=False)
        donde = [expediente] if expediente else self.permitidos
        halladas = buscar(texto, donde, pregunta=self.pregunta)
        self.anotar(f"Buscó «{texto}»", [[f.documento_id, f.pagina] for f in halladas])
        return [
            {
                "fuente": self._pagina(f.documento, f.pagina, f.texto),
                "expediente": f"«{f.documento.expediente.nombre}»",
                "documento": f.documento.nombre_tipo,
                "pagina": f.pagina,
                "texto": f.texto,
            }
            for f in halladas
        ]

    def ver_datos(self, argumentos):
        expediente = self._expediente(argumentos)
        documentos = expediente.documentos.select_related("expediente__tipo").prefetch_related(
            "datos", "fragmentos"
        )
        salida, paginas = [], []
        for documento in documentos:
            campos = {c["clave"]: c for c in (documento.definicion or {}).get("campos", [])}
            textos = {f.pagina: f.texto for f in documento.fragmentos.all()}
            for dato in documento.datos.all():
                campo = campos.get(dato.campo)
                if not campo:
                    continue
                valor = como(dato.valor, campo["formato"])
                resultado = {
                    "documento": documento.nombre_tipo,
                    "campo": campo["nombre"],
                    "valor": valor,
                }
                if dato.corregido_por:
                    texto = f"{campo['nombre']}: {valor}. Lo corrigió {dato.corregido_por}."
                    fuente = self._fuente(
                        texto,
                        tipo="dato",
                        expediente=expediente.pk,
                        documento=documento.pk,
                        dato=dato.pk,
                        nombre=f"{documento.nombre_tipo}, corregido",
                    )
                else:
                    texto = dato.texto_origen
                    fuente = self._pagina(documento, dato.pagina, textos.get(dato.pagina, ""))
                    paginas.append([documento.pk, dato.pagina])
                if not dato.comprobado:
                    resultado["por_revisar"] = dato.motivo
                salida.append(resultado | {"fuente": fuente, "texto": texto})
        self.anotar(
            "Consultó los datos leídos", [list(p) for p in sorted(set(map(tuple, paginas)))]
        )
        return salida

    def listar_observaciones(self, argumentos):
        uno = self._expediente(argumentos, obligatorio=False)
        todos = self.permitidos.con_avance()
        expedientes = {e.pk: e for e in (todos.filter(pk=uno.pk) if uno else todos)}
        self.anotar("Consultó las observaciones", [])
        halladas = (
            Observacion.objects.filter(expediente__in=expedientes)
            .filter(Q(vigente=True) | Q(decisiones__isnull=False))
            .distinct()
            .prefetch_related("decisiones")[:MAX_FILAS]
        )
        resumenes = [self._resumir(e) for e in list(expedientes.values())[:MAX_FILAS]]
        return resumenes + [self._observacion(expedientes[o.expediente_id], o) for o in halladas]

    def _observacion(self, expediente, o):
        decision = o.decisiones.all()[len(o.decisiones.all()) - 1] if o.decisiones.all() else None
        detalle = f" {o.detalle}" if o.detalle else ""
        texto = f"{o.titulo}.{detalle}"
        if decision:
            nota = f": {decision.nota}" if decision.nota else ""
            texto += f" {decision.quien}, {decision.get_accion_display().lower()}{nota}."
        return {
            "fuente": self._fuente(
                texto,
                tipo="observacion",
                expediente=expediente.pk,
                observacion=o.pk,
                nombre=o.titulo,
            ),
            "expediente": f"«{expediente.nombre}»",
            "estado": Observacion.Estado(o.estado).label,
            "gravedad": o.get_gravedad_display(),
            "texto": texto,
        }

    def proponer_reporte(self, argumentos):
        cuales = argumentos.get("cuales") or "todos"
        if self.alcance:
            datos = {"expediente": self.alcance.pk}
        elif cuales in CUALES["enum"]:
            datos = {"ver": "" if cuales == "todos" else cuales}
        else:
            raise ArgumentoNoValido("Ese grupo no existe.")
        elegidos = elegir(self.pregunta.dueno_id, **datos)
        if not elegidos:
            raise ArgumentoNoValido("No hay expedientes de ese grupo. Díselo a la persona.")
        self.propuesta = datos
        self.anotar("Preparó un reporte", [])
        nombres = ", ".join(f"«{e.nombre}»" for e in elegidos)
        texto = f"Reporte en Excel con {_contar(len(elegidos), 'expediente', 'expedientes')}: "
        texto += f"{nombres}. Listo para descargar."
        fuente = self._fuente(texto, tipo="reporte", nombre="Reporte en Excel", **datos)
        return [{"fuente": fuente, "texto": texto}]

    def listar_expedientes(self, _argumentos):
        self.anotar("Consultó la lista de expedientes", [])
        return [self._resumir(e) for e in self.permitidos.con_avance()[:MAX_FILAS]]

    def _resumir(self, e):
        estado = {
            "leyendo": f"{e.listos} de {e.total} documentos leídos",
            "error": _contar(e.con_error, "documento", "documentos") + " con error",
            "resolver": _contar(e.pendientes, "observación", "observaciones") + " por resolver",
            "problema": _contar(e.confirmadas, "problema confirmado", "problemas confirmados"),
            "listo": "nada pendiente",
        }[e.grupo]
        texto = f"«{e.nombre}»: {_contar(e.total, 'documento', 'documentos')}, {estado}."
        return {
            "fuente": self._fuente(texto, tipo="expediente", expediente=e.pk, nombre=e.nombre),
            "expediente": e.pk,
            "texto": texto,
        }
