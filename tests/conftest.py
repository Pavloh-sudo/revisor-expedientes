import pytest
from django.core.cache import cache
from django.test import Client

from ejemplos.generador import EJEMPLOS, generar
from expedientes.alta_proveedor import ALTA_PROVEEDOR
from expedientes.models import Cuenta, Expediente, TipoExpediente


@pytest.fixture(autouse=True)
def entorno(settings, tmp_path):
    """Archivos en una carpeta temporal, sin llave y con las tareas al momento."""
    settings.MEDIA_ROOT = tmp_path
    settings.GEMINI_API_KEY = ""
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()


@pytest.fixture(autouse=True)
def tareas_al_momento():
    from config.celery import app

    app.conf.task_always_eager = True
    yield
    app.conf.task_always_eager = False


@pytest.fixture
def tipo(transactional_db):
    # Las pruebas con transacciones reales vacían la base, incluido el tipo inicial.
    TipoExpediente.objects.get_or_create(
        clave="alta-proveedor",
        defaults={"nombre": "Alta de proveedor", "definicion": ALTA_PROVEEDOR},
    )


@pytest.fixture(scope="session")
def pdfs():
    return {clave: generar(e) for clave, e in EJEMPLOS.items()}


@pytest.fixture
def cuenta(db):
    return Cuenta.objects.create_user("ana")


@pytest.fixture
def client(cuenta):
    """Con la sesión de Ana abierta."""
    navegador = Client()
    navegador.force_login(cuenta)
    return navegador


@pytest.fixture
def expediente(cuenta):
    return Expediente.objects.create(
        dueno=cuenta, nombre="Prueba", tipo=TipoExpediente.objects.get(clave="alta-proveedor")
    )
