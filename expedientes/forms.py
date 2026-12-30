from django import forms
from django.conf import settings

from .models import TipoExpediente


class VariosArchivos(forms.ClearableFileInput):
    allow_multiple_selected = True


class CampoPdfs(forms.FileField):
    widget = VariosArchivos(attrs={"accept": "application/pdf,.pdf"})

    def clean(self, data, initial=None):
        archivos = data if isinstance(data, (list, tuple)) else [data] if data else []
        if not archivos:
            raise forms.ValidationError("Elige al menos un PDF.")
        if len(archivos) > settings.MAX_PDF_POR_ENVIO:
            raise forms.ValidationError(f"El máximo es {settings.MAX_PDF_POR_ENVIO} PDF por envío.")
        errores = []
        for archivo in archivos:
            if archivo.size > settings.MAX_MB_POR_PDF * 1024 * 1024:
                errores.append(f"{archivo.name} pesa más de {settings.MAX_MB_POR_PDF} MB.")
            elif b"%PDF-" not in archivo.read(1024):
                errores.append(f"{archivo.name} no es un PDF.")
            archivo.seek(0)
        if errores:
            raise forms.ValidationError(errores)
        return archivos


class AgregarForm(forms.Form):
    archivos = CampoPdfs(label="Documentos en PDF")
    inventados = forms.BooleanField(
        label="Son documentos inventados, sin datos de personas reales",
        error_messages={"required": "Confirma que son documentos inventados."},
    )

    def __init__(self, *args, invitado=False, **opciones):
        super().__init__(*args, **opciones)
        if not invitado:
            del self.fields["inventados"]


class ExpedienteForm(AgregarForm):
    nombre = forms.CharField(
        max_length=160,
        label="Nombre del expediente",
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    tipo = forms.ModelChoiceField(
        TipoExpediente.objects.all(), label="Tipo de expediente", empty_label=None
    )
    field_order = ["nombre", "tipo", "archivos", "inventados"]
