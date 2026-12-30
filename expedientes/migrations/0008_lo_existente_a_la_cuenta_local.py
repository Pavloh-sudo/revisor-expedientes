from django.contrib.auth.hashers import make_password
from django.db import migrations


def adoptar(apps, _schema):
    """Lo que se creó antes de tener cuentas pasa a la cuenta de esta computadora."""
    Cuenta, Expediente, Pregunta, LlamadaIA = (
        apps.get_model("expedientes", m) for m in ("Cuenta", "Expediente", "Pregunta", "LlamadaIA")
    )
    if not Expediente.objects.exists() and not Pregunta.objects.exists():
        return
    local, _ = Cuenta.objects.get_or_create(
        username="local", defaults={"password": make_password(None)}
    )
    Expediente.objects.update(dueno=local)
    Pregunta.objects.update(dueno=local)
    LlamadaIA.objects.update(cuenta=local)


class Migration(migrations.Migration):
    dependencies = [("expedientes", "0007_cuentas")]
    operations = [migrations.RunPython(adoptar, migrations.RunPython.noop)]
