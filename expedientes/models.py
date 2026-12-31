import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone
from pgvector.django import VectorField

from ia.base import DIMENSIONES


class Cuenta(AbstractUser):
    """Quien usa la aplicación. Un invitado entra sin registro y su espacio se borra solo."""

    LOCAL = "local"  # la de esta computadora; solo se puede usar con DEBUG

    invitado = models.BooleanField(default=False)


class TipoExpediente(models.Model):
    """Qué documentos lleva un expediente y qué datos se sacan de cada uno.

    `definicion` = {"documentos": [{"clave", "nombre", "campos": [{"clave", "nombre", "formato"}]}]}
    """

    clave = models.SlugField(unique=True)
    nombre = models.CharField(max_length=120)
    definicion = models.JSONField()

    def __str__(self):
        return self.nombre

    def documento(self, clave):
        return next((d for d in self.definicion["documentos"] if d["clave"] == clave), None)


def _contar(observaciones):
    """Cuenta aparte de los documentos, para que un conteo no multiplique al otro."""
    propias = observaciones.filter(expediente=models.OuterRef("pk")).order_by()
    return models.Subquery(propias.values("expediente").annotate(n=models.Count("pk")).values("n"))


class ExpedienteQuerySet(models.QuerySet):
    # Cada expediente cae en un solo grupo: lo primero que necesita atención.
    GRUPOS = {
        "leyendo": "Leyendo",
        "error": "Con error",
        "resolver": "Por resolver",
        "problema": "Con problemas",
        "listo": "Nada pendiente",
    }

    def de(self, cuenta):
        return self.filter(dueno=cuenta)

    def con_avance(self):
        E = Documento.Estado
        # Al agrupar, Django no aplica el orden de Meta: hay que pedirlo aquí.
        return (
            self.select_related("tipo")
            .annotate(
                total=models.Count("documentos"),
                listos=models.Count("documentos", filter=models.Q(documentos__estado=E.LISTO)),
                con_error=models.Count("documentos", filter=models.Q(documentos__estado=E.ERROR)),
                pendientes=_contar(Observacion.objects.pendientes()),
                confirmadas=_contar(Observacion.objects.confirmadas()),
            )
            .annotate(
                grupo=models.Case(
                    models.When(
                        total__gt=models.F("listos") + models.F("con_error"),
                        then=models.Value("leyendo"),
                    ),
                    models.When(con_error__gt=0, then=models.Value("error")),
                    models.When(pendientes__gt=0, then=models.Value("resolver")),
                    models.When(confirmadas__gt=0, then=models.Value("problema")),
                    default=models.Value("listo"),
                )
            )
            .order_by("-creado")
        )


class Expediente(models.Model):
    dueno = models.ForeignKey(Cuenta, on_delete=models.CASCADE, related_name="expedientes")
    tipo = models.ForeignKey(TipoExpediente, on_delete=models.PROTECT)
    nombre = models.CharField(max_length=160)
    creado = models.DateTimeField(auto_now_add=True)

    objects = ExpedienteQuerySet.as_manager()

    class Meta:
        ordering = ["-creado"]

    def __str__(self):
        return self.nombre

    def get_absolute_url(self):
        return reverse("expediente", args=[self.pk])


def ruta_pdf(documento, _nombre):
    # El nombre original no toca el disco: solo se guarda para mostrarlo.
    return f"documentos/{uuid.uuid4().hex}.pdf"


def borrar_archivos(documentos):
    """Al borrar un registro, Django deja su PDF en el disco."""
    archivos = [d.archivo for d in documentos]
    transaction.on_commit(lambda: [a.storage.delete(a.name) for a in archivos])


class Documento(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "En espera"
        LEYENDO = "leyendo", "Leyendo"
        LISTO = "listo", "Listo"
        ERROR = "error", "No se pudo leer"

    expediente = models.ForeignKey(Expediente, on_delete=models.CASCADE, related_name="documentos")
    archivo = models.FileField(upload_to=ruta_pdf)
    nombre = models.CharField(max_length=200)
    tipo = models.CharField(max_length=50, blank=True, default="")
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.PENDIENTE)
    error = models.CharField(max_length=300, blank=True, default="")
    paginas = models.PositiveSmallIntegerField(default=0)
    motor = models.CharField(max_length=60, blank=True, default="")
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.nombre

    @property
    def en_proceso(self):
        return self.estado in (self.Estado.PENDIENTE, self.Estado.LEYENDO)

    @property
    def se_puede_reintentar(self):
        """Con error, o detenido porque el trabajador se cerró a la mitad."""
        detenido = self.en_proceso and self.actualizado < timezone.now() - timedelta(minutes=5)
        return self.estado == self.Estado.ERROR or detenido

    @property
    def definicion(self):
        return self.expediente.tipo.documento(self.tipo)

    @property
    def nombre_tipo(self):
        return self.definicion["nombre"] if self.definicion else "Tipo no reconocido"

    @property
    def numeros(self):
        return range(1, self.paginas + 1)

    def marcar(self, estado, error=""):
        self.estado = estado
        self.error = error[:300]
        self.save(update_fields=["estado", "error", "actualizado"])


class Fragmento(models.Model):
    """Texto de una página, con lo necesario para buscarla por palabras y por significado."""

    documento = models.ForeignKey(Documento, on_delete=models.CASCADE, related_name="fragmentos")
    pagina = models.PositiveSmallIntegerField()
    texto = models.TextField()
    simple = models.TextField(blank=True, default="", editable=False)  # sin acentos
    palabras = models.GeneratedField(
        expression=SearchVector("simple", config="spanish"),
        output_field=SearchVectorField(),
        db_persist=True,
    )
    vector = VectorField(dimensions=DIMENSIONES, null=True, blank=True)
    # Vectores de modelos distintos no se pueden comparar.
    modelo_vector = models.CharField(max_length=60, blank=True, default="")

    class Meta:
        ordering = ["pagina"]
        constraints = [
            models.UniqueConstraint(fields=["documento", "pagina"], name="fragmento_pagina_unica")
        ]
        indexes = [GinIndex(fields=["palabras"], name="fragmento_palabras")]


class DatoExtraido(models.Model):
    documento = models.ForeignKey(Documento, on_delete=models.CASCADE, related_name="datos")
    campo = models.CharField(max_length=50)
    valor = models.TextField()
    pagina = models.PositiveSmallIntegerField()
    texto_origen = models.TextField()
    comprobado = models.BooleanField(default=False)
    motivo = models.CharField(max_length=200, blank=True, default="")
    corregido_por = models.CharField(max_length=80, blank=True, default="")

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["documento", "campo"], name="dato_campo_unico")
        ]


class ObservacionQuerySet(models.QuerySet):
    def pendientes(self):
        return self.filter(vigente=True, estado=Observacion.Estado.PENDIENTE)

    def confirmadas(self):
        return self.filter(vigente=True, estado=Observacion.Estado.ACEPTADA)


class Observacion(models.Model):
    """Algo que falta o no coincide. La encuentra una regla y la resuelve una persona."""

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        ACEPTADA = "aceptada", "Confirmada"
        CORREGIDA = "corregida", "Corregida"
        DESCARTADA = "descartada", "Descartada"

    class Gravedad(models.IntegerChoices):
        ALTA = 1, "Importante"
        MEDIA = 2, "Por confirmar"

    expediente = models.ForeignKey(
        Expediente, on_delete=models.CASCADE, related_name="observaciones"
    )
    regla = models.CharField(max_length=60)
    # Regla y valores comparados. Si los valores cambian, es otra observación.
    huella = models.CharField(max_length=64)
    gravedad = models.PositiveSmallIntegerField(choices=Gravedad)
    titulo = models.CharField(max_length=200)
    detalle = models.TextField(blank=True, default="")
    origenes = models.JSONField(default=list)  # [{"documento": id, "campo": clave}]
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.PENDIENTE)
    vigente = models.BooleanField(default=True)  # falso cuando la regla ya no la encuentra
    creada = models.DateTimeField(auto_now_add=True)

    objects = ObservacionQuerySet.as_manager()

    class Meta:
        ordering = ["gravedad", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["expediente", "huella"], name="observacion_unica")
        ]

    def __str__(self):
        return self.titulo

    @property
    def pendiente(self):
        return self.vigente and self.estado == self.Estado.PENDIENTE

    @property
    def confirmada(self):
        return self.vigente and self.estado == self.Estado.ACEPTADA

    @property
    def se_puede_reabrir(self):
        """Una corrección se deshace aunque la regla ya no encuentre la observación."""
        return self.estado == self.Estado.CORREGIDA or (self.vigente and not self.pendiente)


class Decision(models.Model):
    """Historial. Solo se agrega; nunca se modifica."""

    class Accion(models.TextChoices):
        ACEPTAR = "aceptar", "Confirmó el problema"
        CORREGIR = "corregir", "Corrigió un dato"
        DESCARTAR = "descartar", "Descartó la observación"
        REABRIR = "reabrir", "La volvió a abrir"

    observacion = models.ForeignKey(
        Observacion, on_delete=models.CASCADE, related_name="decisiones"
    )
    accion = models.CharField(max_length=10, choices=Accion)
    quien = models.CharField(max_length=80)
    nota = models.TextField(blank=True, default="")
    # Solo al corregir: qué dato cambió y cómo estaba, para poder deshacerlo.
    cambio = models.JSONField(null=True, blank=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]


class Pregunta(models.Model):
    """Una pregunta y su respuesta. Sin expediente, se pregunta sobre todos los de la cuenta."""

    class Estado(models.TextChoices):
        PENSANDO = "pensando", "Buscando"
        LISTA = "lista", "Lista"
        ERROR = "error", "No se pudo responder"

    dueno = models.ForeignKey(Cuenta, on_delete=models.CASCADE, related_name="preguntas")
    expediente = models.ForeignKey(
        Expediente, on_delete=models.CASCADE, null=True, blank=True, related_name="preguntas"
    )
    texto = models.CharField(max_length=500)
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.PENSANDO)
    # [{"accion": texto, "paginas": [[documento, página]]}]: lo que hizo el agente
    pasos = models.JSONField(default=list)
    # [{"texto": frase, "citas": [{"tipo", ...}]}]. Vacía: no se encontró sustento.
    frases = models.JSONField(default=list)
    # Reporte que propuso el agente: {"ver": grupo} o {"expediente": pk}. La persona lo descarga.
    propuesta = models.JSONField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True, default="")
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.texto

    def save(self, **opciones):
        if self.expediente:
            self.dueno_id = self.expediente.dueno_id
        super().save(**opciones)

    @property
    def detenida(self):
        """El trabajador se cerró a la mitad: ya no va a responder."""
        limite = timezone.now() - timedelta(minutes=3)
        return self.estado == self.Estado.PENSANDO and self.actualizada < limite

    @property
    def pensando(self):
        return self.estado == self.Estado.PENSANDO and not self.detenida

    @property
    def consumo(self):
        llamadas = self.llamadas.all()
        return {
            "veces": len(llamadas),
            "segundos": sum(ll.duracion_ms for ll in llamadas) / 1000,
            "costo": sum(ll.costo_estimado for ll in llamadas),
        }


class LlamadaIA(models.Model):
    # Se conserva aunque se borre lo demás: el gasto ya ocurrió.
    cuenta = models.ForeignKey(
        Cuenta, on_delete=models.SET_NULL, null=True, blank=True, related_name="llamadas"
    )
    documento = models.ForeignKey(
        Documento, on_delete=models.SET_NULL, null=True, blank=True, related_name="llamadas"
    )
    pregunta = models.ForeignKey(
        Pregunta, on_delete=models.SET_NULL, null=True, blank=True, related_name="llamadas"
    )
    motivo = models.CharField(max_length=40)
    modelo = models.CharField(max_length=60)
    tokens_entrada = models.PositiveIntegerField(default=0)
    tokens_salida = models.PositiveIntegerField(default=0)
    # Lo que costaría en la versión de pago; en la capa gratis no se cobra.
    costo_estimado = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal(0))
    duracion_ms = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True, default="")
    creada = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-creada"]


class Medicion(models.Model):
    """Una corrida contra expedientes y preguntas de respuesta conocida."""

    modelo = models.CharField(max_length=60)
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)
    terminada = models.DateTimeField(null=True, blank=True)
    # Un renglón por expediente y otro por pregunta. Se agregan conforme terminan.
    lecturas = models.JSONField(default=list)
    respuestas = models.JSONField(default=list)
    por_leer = models.PositiveSmallIntegerField(default=0)
    por_preguntar = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-pk"]

    @property
    def corriendo(self):
        """Falso si terminó o si el comando se cerró a la mitad."""
        limite = timezone.now() - timedelta(minutes=10)
        return not self.terminada and self.actualizada > limite
