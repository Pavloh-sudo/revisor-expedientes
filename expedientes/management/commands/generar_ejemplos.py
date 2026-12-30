import json
from pathlib import Path

from django.core.management.base import BaseCommand

from ejemplos.generador import EJEMPLOS, esperado, generar


class Command(BaseCommand):
    help = "Escribe los expedientes inventados y su respuesta esperada."

    def add_arguments(self, parser):
        parser.add_argument("--destino", default="ejemplos/salida")

    def handle(self, destino, **_):
        for ejemplo in EJEMPLOS.values():
            carpeta = Path(destino) / ejemplo.clave
            carpeta.mkdir(parents=True, exist_ok=True)
            for nombre, contenido in generar(ejemplo).items():
                (carpeta / nombre).write_bytes(contenido)
            respuesta = {"datos": esperado(ejemplo), "errores": ejemplo.errores}
            (carpeta / "esperado.json").write_text(
                json.dumps(respuesta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.stdout.write(f"{carpeta}: {len(ejemplo.documentos)} documentos")
