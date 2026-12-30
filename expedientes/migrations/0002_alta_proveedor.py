from django.db import migrations

from expedientes.alta_proveedor import ALTA_PROVEEDOR


def crear(apps, _):
    apps.get_model("expedientes", "TipoExpediente").objects.update_or_create(
        clave="alta-proveedor",
        defaults={"nombre": "Alta de proveedor", "definicion": ALTA_PROVEEDOR},
    )


class Migration(migrations.Migration):
    dependencies = [("expedientes", "0001_initial")]
    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
