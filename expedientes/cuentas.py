"""Entrar, probar como invitado y salir. Cada cuenta ve solo lo suyo."""

import hashlib
import secrets
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.db import connection, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import Cuenta, Documento, borrar_archivos

MAX_FALLOS = 8
ESPERA_FALLOS = 15 * 60


class LimiteDeInvitado(Exception):
    """El mensaje se muestra a la persona."""


def revisar_limite(cuenta, documentos_nuevos=0):
    """Solo los invitados tienen tope. Cuenta llamadas, que no se borran con los expedientes."""
    if not cuenta.invitado:
        return
    if cuenta.llamadas.count() >= settings.INVITADO_LLAMADAS:
        raise LimiteDeInvitado("Ya usaste todo lo que incluye la prueba como invitado.")
    tope = settings.INVITADO_DOCUMENTOS
    if Documento.objects.filter(expediente__dueno=cuenta).count() + documentos_nuevos > tope:
        raise LimiteDeInvitado(
            f"Como invitado puedes tener hasta {tope} documentos. Elimina un expediente."
        )


def direccion_ip(request):
    # La última dirección la escribió nuestro proxy; las anteriores las pudo inventar cualquiera.
    reenviada = request.headers.get("X-Forwarded-For", "") if settings.DETRAS_DE_PROXY else ""
    return reenviada.split(",")[-1].strip() or request.META.get("REMOTE_ADDR", "")


def _clave(que, *partes):
    # Con huella: la caché no guarda cuentas ni direcciones legibles.
    return f"{que}:{hashlib.sha256('|'.join(partes).encode()).hexdigest()}"


def _sumar(clave, segundos):
    """Cuenta dentro de una ventana de tiempo y devuelve cuántas van."""
    cache.add(clave, 0, segundos)
    try:
        return cache.incr(clave)
    except ValueError:  # venció entre las dos líneas
        cache.set(clave, 1, segundos)
        return 1


class EntrarForm(AuthenticationForm):
    error_messages = {
        "invalid_login": "La cuenta o la contraseña no coinciden. Revisa mayúsculas y acentos.",
        "inactive": "Esta cuenta está desactivada.",
        "pausa": "Van muchos intentos. Espera 15 minutos y vuelve a intentar.",
    }

    def clean(self):
        cuenta = self.cleaned_data.get("username", "").casefold()
        clave = _clave("fallos", direccion_ip(self.request), cuenta)
        if cache.get(clave, 0) >= MAX_FALLOS:
            raise forms.ValidationError(self.error_messages["pausa"], code="pausa")
        try:
            return super().clean()
        except forms.ValidationError:
            _sumar(clave, ESPERA_FALLOS)
            raise


class Entrar(LoginView):
    template_name = "cuentas/entrar.html"
    authentication_form = EntrarForm
    redirect_authenticated_user = True

    def get_context_data(self, **extra):
        horas = settings.INVITADO_HORAS
        return super().get_context_data(**extra) | {"local": settings.DEBUG, "horas": horas}


@login_not_required
@require_POST
def probar(request):
    if request.user.is_authenticated:
        return redirect("lista")
    if _sumar(_clave("invitados", direccion_ip(request)), 3600) > settings.INVITADOS_POR_HORA:
        messages.error(request, "Se abrieron muchas pruebas desde tu red. Intenta en una hora.")
        return redirect("entrar")
    cuenta = Cuenta.objects.create_user(f"invitado-{secrets.token_hex(6)}", invitado=True)
    login(request, cuenta)
    request.session.set_expiry(settings.INVITADO_HORAS * 3600)
    return redirect("lista")


@login_not_required
@require_POST
def entrar_local(request):
    """Sin contraseña y solo en esta computadora: con DEBUG apagado la ruta no existe."""
    if not settings.DEBUG:
        raise Http404
    cuenta, nueva = Cuenta.objects.get_or_create(username=Cuenta.LOCAL)
    if nueva:
        cuenta.set_unusable_password()
        cuenta.save()
    login(request, cuenta)
    return redirect("lista")


@require_POST
def salir(request):
    cuenta = request.user
    logout(request)
    if cuenta.invitado:
        borrar_cuenta(cuenta)
        messages.success(request, "Se borró tu espacio de prueba.")
    return redirect("entrar")


@transaction.atomic
def borrar_cuenta(cuenta):
    borrar_archivos(Documento.objects.filter(expediente__dueno=cuenta))
    cuenta.delete()


def borrar_invitados_vencidos():
    limite = timezone.now() - timedelta(hours=settings.INVITADO_HORAS)
    vencidos = Cuenta.objects.filter(invitado=True, date_joined__lt=limite)
    for cuenta in vencidos:
        borrar_cuenta(cuenta)
    return len(vencidos)


@login_not_required
@require_GET
def salud(_request):
    """Para Docker y el despliegue: responde si también hay base de datos."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse("bien", content_type="text/plain")


def sesion_vencida(get_response):
    """HTMX seguiría la redirección y pondría la pantalla de entrada dentro de un panel."""

    def responder(request):
        respuesta = get_response(request)
        a_entrar = respuesta.status_code == 302 and respuesta.url.startswith(settings.LOGIN_URL)
        if request.htmx and a_entrar and not request.user.is_authenticated:
            return HttpResponse(status=204, headers={"HX-Refresh": "true"})
        return respuesta

    return responder
