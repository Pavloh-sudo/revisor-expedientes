import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def dueno(related_name):
    return models.ForeignKey(
        on_delete=django.db.models.deletion.CASCADE,
        related_name=related_name,
        to=settings.AUTH_USER_MODEL,
    )


class Migration(migrations.Migration):
    dependencies = [("expedientes", "0008_lo_existente_a_la_cuenta_local")]
    operations = [
        migrations.AlterField("expediente", "dueno", dueno("expedientes")),
        migrations.AlterField("pregunta", "dueno", dueno("preguntas")),
    ]
