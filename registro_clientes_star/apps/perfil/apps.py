from django.apps import AppConfig


class PerfilConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.perfil"
    verbose_name = "Perfil y personal"

    def ready(self):
        from . import signals  # noqa: F401
