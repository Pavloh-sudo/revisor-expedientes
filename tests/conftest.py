import pytest

from ejemplos.generador import EJEMPLOS, generar
from expedientes.models import Expediente, TipoExpediente


@pytest.fixture(autouse=True)
def entorno(settings, tmp_path):
    """Archivos en una carpeta temporal, sin llave y con las tareas al momento."""
    settings.MEDIA_ROOT = tmp_path
    settings.GEMINI_API_KEY = ""


@pytest.fixture(autouse=True)
def tareas_al_momento():
    from config.celery import app

    app.conf.task_always_eager = True
    yield
    app.conf.task_always_eager = False


@pytest.fixture(scope="session")
def pdfs():
    return {clave: generar(e) for clave, e in EJEMPLOS.items()}


@pytest.fixture
def expediente(db):
    return Expediente.objects.create(
        nombre="Prueba", tipo=TipoExpediente.objects.get(clave="alta-proveedor")
    )
