"""
Suma al catálogo las aclaraciones de validez de la oferta, forma
de pago y plazo de ejecución (si no existen ya con ese título).
Los textos son una base: se ajustan desde el admin.
"""

from django.db import migrations

NUEVAS = [
    (
        "Validez de la oferta",
        "La presente oferta tiene una validez de **quince (15) días corridos** "
        "desde su fecha de emisión.",
        70,
    ),
    (
        "Forma de pago",
        "A convenir con el cliente al momento de la aprobación del presupuesto.",
        80,
    ),
    (
        "Plazo de ejecución",
        "A coordinar con el cliente una vez aprobado el presupuesto, sujeto a "
        "la disponibilidad de materiales y de personal técnico.",
        90,
    ),
]


def cargar(apps, schema_editor):
    Aclaracion = apps.get_model("common", "AclaracionPresupuesto")

    for titulo, texto, orden in NUEVAS:
        if not Aclaracion.objects.filter(titulo__iexact=titulo).exists():
            Aclaracion.objects.create(
                titulo=titulo, texto=texto, orden=orden, por_defecto=True,
            )


def quitar(apps, schema_editor):
    Aclaracion = apps.get_model("common", "AclaracionPresupuesto")
    Aclaracion.objects.filter(
        titulo__in=[titulo for titulo, _, _ in NUEVAS],
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0002_aclaraciones_iniciales"),
    ]

    operations = [
        migrations.RunPython(cargar, quitar),
    ]
