"""
Proyectos aprobados que ya tienen una OT iniciada (de antes de que
iniciar una OT moviera el proyecto) pasan a EN_EJECUCION, con la
fecha de inicio de su primera OT si no tenían una.
"""

from django.db import migrations
from django.utils import timezone

ESTADOS_OT_INICIADAS = ("EN_PROCESO", "PAUSADA", "FINALIZADA")


def pasar_a_ejecucion(apps, schema_editor):
    Proyecto = apps.get_model("proyecto", "Proyecto")
    OrdenTrabajo = apps.get_model("orden_trabajo", "OrdenTrabajo")

    for proyecto in Proyecto.objects.filter(estado="APROBADO"):
        primera = (
            OrdenTrabajo.objects
            .filter(
                proyecto_id=proyecto.pk,
                estado__in=ESTADOS_OT_INICIADAS,
                fecha_inicio__isnull=False,
            )
            .order_by("fecha_inicio")
            .first()
        )
        if primera is None:
            continue

        campos = {"estado": "EN_EJECUCION"}
        if proyecto.fecha_inicio is None:
            fecha = timezone.localtime(primera.fecha_inicio).date()
            minimo = proyecto.fecha_creacion
            if proyecto.fecha_respuesta_cliente:
                minimo = max(
                    minimo,
                    timezone.localtime(proyecto.fecha_respuesta_cliente).date(),
                )
            if fecha >= minimo:
                campos["fecha_inicio"] = fecha

        Proyecto.objects.filter(pk=proyecto.pk).update(**campos)


class Migration(migrations.Migration):
    dependencies = [
        ("proyecto", "0014_creado_por"),
        ("orden_trabajo", "0019_cancelacion"),
    ]

    operations = [
        migrations.RunPython(pasar_a_ejecucion, migrations.RunPython.noop),
    ]
