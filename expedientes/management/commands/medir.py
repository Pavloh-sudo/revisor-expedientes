from django.core.management.base import BaseCommand

from expedientes.medicion import Medidor, resumir
from ia import obtener_motor


def _de(par):
    bien, total = par
    return f"{bien} de {total} ({bien / total:.0%})" if total else "sin casos"


class Command(BaseCommand):
    help = "Procesa expedientes y preguntas de respuesta conocida y mide los aciertos."

    def add_arguments(self, parser):
        parser.add_argument("--formato", choices=["conocido", "otro"], default="")
        parser.add_argument(
            "--por-minuto", type=int, default=14, help="Llamadas al modelo. 0 es sin límite."
        )

    def handle(self, formato, por_minuto, **_):
        if obtener_motor().modelo == "simulado":
            por_minuto = 0
        medicion = Medidor(formato, por_minuto, self._avisar).correr()
        self._avisar(f"\nMedición {medicion.pk} con {medicion.modelo}\n")
        self._avisar("| | Formato conocido | Formato nuevo | Total |\n|---|---|---|---|")
        partes = [resumir(medicion, f) for f in ("conocido", "otro", "")]
        for nombre, clave in {
            "Datos bien leídos": "datos",
            "Errores sembrados que detectó": "errores",
            "Respuestas correctas": "respuestas",
            "Citas que abren el lugar correcto": "citas",
            "Dijo «no lo encontré» cuando no estaba": "no_estaban",
        }.items():
            self._avisar(f"| {nombre} | {' | '.join(_de(p[clave]) for p in partes)} |")
        for nombre, clave in {
            "Datos mal leídos que pasaron sin aviso": "sin_aviso",
            "Falsas alarmas": "falsas",
        }.items():
            self._avisar(f"| {nombre} | {' | '.join(str(p[clave]) for p in partes)} |")
        for nombre, clave in {"expediente": "expediente", "pregunta": "pregunta"}.items():
            celdas = [f"{p[clave]['costo']:.4f} USD, {p[clave]['segundos']:.1f} s" for p in partes]
            self._avisar(f"| Por {nombre} | {' | '.join(celdas)} |")

    def _avisar(self, texto):
        self.stdout.write(texto)
        self.stdout.flush()
