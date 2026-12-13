"""
Carga las aclaraciones comerciales del modelo de presupuesto
(0000_PRESUPUESTO). Sólo si el catálogo está vacío.
"""

from django.db import migrations

ACLARACIONES = [
    ("IVA", "21%."),
    ("Moneda", "Los valores se encuentran expresados en **{moneda}**."),
    (
        "Medios de elevación",
        "No se incluye el uso de plataforma elevadora para trabajos que "
        "superen los 2 metros de altura.",
    ),
    (
        "Higiene y Seguridad",
        "No se contempla la provisión de técnico en Higiene y Seguridad.",
    ),
    (
        "Disponibilidad de insumos",
        "En caso de requerir materiales de proveedores, el plazo estimado de "
        "provisión es de **diez (10) días hábiles**, sujeto a disponibilidad.",
    ),
    (
        "Intervención técnica",
        "El servicio contempla la asistencia de **personal técnico en zona**, "
        "garantizando una respuesta eficiente y acorde a las necesidades "
        "operativas.",
    ),
]


def cargar(apps, schema_editor):
    Aclaracion = apps.get_model("common", "AclaracionPresupuesto")

    if Aclaracion.objects.exists():
        return

    Aclaracion.objects.bulk_create(
        Aclaracion(titulo=titulo, texto=texto, orden=orden * 10, por_defecto=True)
        for orden, (titulo, texto) in enumerate(ACLARACIONES, start=1)
    )


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0001_presupuesto_pdf"),
    ]

    operations = [
        migrations.RunPython(cargar, migrations.RunPython.noop),
    ]
