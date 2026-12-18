import apps.perfil.models
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Perfil',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='Última actualización')),
                ('is_active', models.BooleanField(default=True, verbose_name='Activo')),
                ('foto', models.ImageField(blank=True, upload_to=apps.perfil.models.ruta_foto, verbose_name='Foto')),
                ('firma_imagen', models.ImageField(blank=True, help_text='Firma escaneada o fotografiada, preferentemente con fondo blanco o transparente.', upload_to=apps.perfil.models.ruta_firma, verbose_name='Imagen de la firma')),
                ('firma_texto', models.TextField(blank=True, default='', help_text='Un dato por renglón. Si queda vacío se usan nombre, cargo, teléfono y correo.', verbose_name='Datos debajo de la firma')),
                ('usuario', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='perfil', to=settings.AUTH_USER_MODEL, verbose_name='Usuario')),
            ],
            options={
                'verbose_name': 'Perfil',
                'verbose_name_plural': 'Perfiles',
            },
        ),
    ]
