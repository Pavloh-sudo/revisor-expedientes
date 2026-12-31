import os
from decimal import Decimal
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.environ.get("DEBUG") == "1"
DETRAS_DE_PROXY = os.environ.get("DETRAS_DE_PROXY") == "1"

SECRET_KEY = os.environ.get("SECRET_KEY") or ("solo-para-desarrollo" if DEBUG else "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Falta SECRET_KEY.")
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.humanize",
    "django.contrib.messages",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "django_htmx",
    "expedientes",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "expedientes.cuentas.sesion_vencida",
    # Toda pantalla pide sesión, salvo las marcadas con login_not_required.
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
]
AUTH_USER_MODEL = "expedientes.Cuenta"
LOGIN_URL = "/entrar/"
LOGIN_REDIRECT_URL = "/"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{v}"}
    for v in (
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "UserAttributeSimilarityValidator",
    )
]
SECURE_CSP = {
    "default-src": [CSP.SELF],
    # Los estilos en línea dan nombre a cada transición; no hay scripts en línea.
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^salud/$"]
    SECURE_HSTS_SECONDS = 30 * 24 * 3600
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
if DETRAS_DE_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # HSTS solo para este nombre: el servidor puede tener otros sitios bajo el mismo dominio.
    SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "expedientes.contexto.motor",
            ]
        },
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DATABASE_NAME", "revisor"),
        "USER": os.environ.get("DATABASE_USER", "revisor"),
        "PASSWORD": os.environ.get("DATABASE_PASSWORD", "revisor"),
        "HOST": os.environ.get("DATABASE_HOST", "localhost"),
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Mexico_City"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
WHITENOISE_USE_FINDERS = DEBUG
if not DEBUG:
    # Con huella en el nombre: el navegador los guarda y cambian solos al publicar.
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }
# Los PDF no se publican por URL: solo se ven como imagen desde el expediente.
MEDIA_ROOT = os.environ.get("MEDIA_ROOT", BASE_DIR / "media")

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}
}

CELERY_BROKER_URL = REDIS_URL
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 180
# Las preguntas tienen su propio trabajador: leer muchos PDF no las hace esperar.
CELERY_TASK_ROUTES = {"expedientes.tasks.responder_pregunta": {"queue": "preguntas"}}
CELERY_BEAT_SCHEDULE = {
    "borrar-invitados": {"task": "expedientes.tasks.borrar_invitados", "schedule": 3600}
}
CELERY_BEAT_SCHEDULE_FILENAME = "/tmp/celerybeat"

# Límites de carga
MAX_MB_POR_PDF = 10
MAX_PAGINAS_POR_PDF = 40
MAX_PDF_POR_ENVIO = 20

# Invitados: entran sin registro, con tope y con fecha de borrado
INVITADO_HORAS = 24
INVITADO_DOCUMENTOS = 40
INVITADO_LLAMADAS = 150
INVITADOS_POR_HORA = 10  # por dirección

# IA: sin llave se usa el motor simulado
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
GEMINI_MODEL_VECTORES = os.environ.get("GEMINI_MODEL_VECTORES") or "gemini-embedding-2"

# Tope del costo estimado de un día, sumando todas las cuentas
LIMITE_DIARIO_USD = Decimal(os.environ.get("LIMITE_DIARIO_USD") or "0.50")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"consola": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["consola"], "level": "INFO"},
}
