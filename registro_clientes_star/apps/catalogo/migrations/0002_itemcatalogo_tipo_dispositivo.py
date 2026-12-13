from django.db import migrations, models


class Migration(migrations.Migration):
    """Agrega el tipo Dispositivo al catálogo general."""

    dependencies = [
        ("catalogo", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="itemcatalogo",
            name="tipo",
            field=models.CharField(
                choices=[
                    ("DISPOSITIVO", "Dispositivo"),
                    ("MATERIAL", "Material"),
                    ("INSUMO", "Insumo"),
                    ("MANO_OBRA", "Mano de obra"),
                    ("SERVICIO", "Servicio"),
                    ("LICENCIA", "Licencia"),
                    ("VIATICO", "Viático"),
                    ("OTRO", "Otro"),
                ],
                db_index=True,
                help_text="Tipo comercial u operativo del concepto.",
                max_length=20,
                verbose_name="Tipo",
            ),
        ),
    ]
