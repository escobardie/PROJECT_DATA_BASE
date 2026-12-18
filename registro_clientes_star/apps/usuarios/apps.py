from django.apps import AppConfig


class UsuariosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.usuarios"
    verbose_name = "Usuarios"

    def ready(self):
        # Registra las señales (caché de grupos del usuario).
        from apps.usuarios.signals import usuario  # noqa: F401
