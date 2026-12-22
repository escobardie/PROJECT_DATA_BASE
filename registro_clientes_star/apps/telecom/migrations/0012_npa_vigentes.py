"""
Carga las dos NPA vigentes de Telecom y les asigna los ítems
que ya estaban en el catálogo, según su tipo.

Si hay un único cliente cuya razón social dice "Telecom", lo
deja como cliente de la Configuración Telecom.
"""

from django.db import migrations

NPA_VIGENTES = (
    ("7600035323", "MANO_DE_OBRA", "Mano de obra"),
    ("7600035344", "MATERIAL", "Materiales - obras menores"),
)


def cargar_npa(apps, schema_editor):
    NpaTelecom = apps.get_model("telecom", "NpaTelecom")
    ConceptoTelecom = apps.get_model("telecom", "ConceptoTelecom")

    for numero, tipo, descripcion in NPA_VIGENTES:
        npa, _ = NpaTelecom.objects.get_or_create(
            numero=numero,
            defaults={
                "tipo": tipo,
                "descripcion": descripcion,
                "vigente": True,
            },
        )

        ConceptoTelecom.objects.filter(
            tipo=tipo,
            npa__isnull=True,
        ).update(npa=npa)


def configurar_cliente(apps, schema_editor):
    ConfiguracionTelecom = apps.get_model("telecom", "ConfiguracionTelecom")
    CuentaCliente = apps.get_model("cuenta_cliente", "CuentaCliente")

    if ConfiguracionTelecom.objects.exists():
        return

    candidatos = list(
        CuentaCliente.objects
        .filter(razon_social__icontains="telecom")
        .values_list("pk", flat=True)[:2]
    )

    if len(candidatos) == 1:
        ConfiguracionTelecom.objects.create(cuenta_cliente_id=candidatos[0])


def deshacer(apps, schema_editor):
    ConceptoTelecom = apps.get_model("telecom", "ConceptoTelecom")
    ConceptoTelecom.objects.update(npa=None)


class Migration(migrations.Migration):

    dependencies = [
        ("telecom", "0011_npa_y_configuracion"),
    ]

    operations = [
        migrations.RunPython(cargar_npa, deshacer),
        migrations.RunPython(configurar_cliente, migrations.RunPython.noop),
    ]
