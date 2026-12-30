import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import models
from django.urls import reverse
from django.utils import timezone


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


class ExpedienteQuerySet(models.QuerySet):
    def con_avance(self):
        E = Documento.Estado
        # Al agrupar, Django no aplica el orden de Meta: hay que pedirlo aquí.
        return (
            self.select_related("tipo")
            .annotate(
                total=models.Count("documentos"),
                listos=models.Count("documentos", filter=models.Q(documentos__estado=E.LISTO)),
                con_error=models.Count("documentos", filter=models.Q(documentos__estado=E.ERROR)),
            )
            .order_by("-creado")
        )


class Expediente(models.Model):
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
    """Texto de una página. En la fase 3 se le agrega su vector."""

    documento = models.ForeignKey(Documento, on_delete=models.CASCADE, related_name="fragmentos")
    pagina = models.PositiveSmallIntegerField()
    texto = models.TextField()

    class Meta:
        ordering = ["pagina"]
        constraints = [
            models.UniqueConstraint(fields=["documento", "pagina"], name="fragmento_pagina_unica")
        ]


class DatoExtraido(models.Model):
    documento = models.ForeignKey(Documento, on_delete=models.CASCADE, related_name="datos")
    campo = models.CharField(max_length=50)
    valor = models.TextField()
    pagina = models.PositiveSmallIntegerField()
    texto_origen = models.TextField()
    comprobado = models.BooleanField(default=False)
    motivo = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["documento", "campo"], name="dato_campo_unico")
        ]


class LlamadaIA(models.Model):
    documento = models.ForeignKey(
        Documento, on_delete=models.SET_NULL, null=True, blank=True, related_name="llamadas"
    )
    motivo = models.CharField(max_length=40)
    modelo = models.CharField(max_length=60)
    tokens_entrada = models.PositiveIntegerField(default=0)
    tokens_salida = models.PositiveIntegerField(default=0)
    # Lo que costaría en la versión de pago; en la capa gratis no se cobra.
    costo_estimado = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal(0))
    duracion_ms = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True, default="")
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creada"]
