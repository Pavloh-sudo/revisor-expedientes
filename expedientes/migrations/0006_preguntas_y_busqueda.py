import django.contrib.postgres.indexes
import django.contrib.postgres.search
import django.db.models.deletion
import pgvector.django.vector
from django.db import migrations, models
from pgvector.django import VectorExtension

from expedientes.comprobacion import sin_acentos


def llenar(apps, _):
    Fragmento = apps.get_model("expedientes", "Fragmento")
    fragmentos = list(Fragmento.objects.only("texto"))
    for f in fragmentos:
        f.simple = sin_acentos(f.texto)
    Fragmento.objects.bulk_update(fragmentos, ["simple"], batch_size=500)


class Migration(migrations.Migration):
    dependencies = [
        ("expedientes", "0005_cambio_para_deshacer"),
    ]

    operations = [
        VectorExtension(),
        migrations.CreateModel(
            name="Pregunta",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("texto", models.CharField(max_length=500)),
                (
                    "estado",
                    models.CharField(
                        choices=[
                            ("pensando", "Buscando"),
                            ("lista", "Lista"),
                            ("error", "No se pudo responder"),
                        ],
                        default="pensando",
                        max_length=10,
                    ),
                ),
                ("pasos", models.JSONField(default=list)),
                ("frases", models.JSONField(default=list)),
                ("error", models.CharField(blank=True, default="", max_length=300)),
                ("creada", models.DateTimeField(auto_now_add=True)),
                ("actualizada", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["pk"],
            },
        ),
        migrations.AddField(
            model_name="fragmento",
            name="modelo_vector",
            field=models.CharField(blank=True, default="", max_length=60),
        ),
        migrations.AddField(
            model_name="fragmento",
            name="simple",
            field=models.TextField(blank=True, default="", editable=False),
        ),
        migrations.AddField(
            model_name="fragmento",
            name="vector",
            field=pgvector.django.vector.VectorField(blank=True, dimensions=768, null=True),
        ),
        migrations.AddField(
            model_name="pregunta",
            name="expediente",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="preguntas",
                to="expedientes.expediente",
            ),
        ),
        migrations.AddField(
            model_name="llamadaia",
            name="pregunta",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="llamadas",
                to="expedientes.pregunta",
            ),
        ),
        migrations.RunPython(llenar, migrations.RunPython.noop),
        migrations.AddField(
            model_name="fragmento",
            name="palabras",
            field=models.GeneratedField(
                db_persist=True,
                expression=django.contrib.postgres.search.SearchVector("simple", config="spanish"),
                output_field=django.contrib.postgres.search.SearchVectorField(),
            ),
        ),
        migrations.AddIndex(
            model_name="fragmento",
            index=django.contrib.postgres.indexes.GinIndex(
                fields=["palabras"], name="fragmento_palabras"
            ),
        ),
    ]
