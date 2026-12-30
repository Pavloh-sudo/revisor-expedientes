from django.db import migrations

from expedientes.alta_proveedor import ALTA_PROVEEDOR


def actualizar(apps, _):
    apps.get_model("expedientes", "TipoExpediente").objects.filter(clave="alta-proveedor").update(
        definicion=ALTA_PROVEEDOR
    )


class Migration(migrations.Migration):
    dependencies = [("expedientes", "0003_observaciones")]
    operations = [migrations.RunPython(actualizar, migrations.RunPython.noop)]
