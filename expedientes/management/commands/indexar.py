from django.core.management.base import BaseCommand

from expedientes.models import Documento
from expedientes.tasks import indexar_documento


class Command(BaseCommand):
    help = "Prepara para la búsqueda los documentos ya leídos."

    def handle(self, **_):
        documentos = Documento.objects.filter(estado=Documento.Estado.LISTO)
        for documento in documentos:
            indexar_documento.delay(documento.pk)
        self.stdout.write(f"{documentos.count()} documentos en la cola.")
