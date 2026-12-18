from django.apps import AppConfig


class PortalConfig(AppConfig):
    """
    Frontend web para el trabajo diario de los roles internos
    (técnicos, gerencia, auditores, creadores de proyecto).

    No define modelos: usa los de las apps de dominio y
    reutiliza sus reglas (apps.usuarios.permissions), sus
    filtros de alcance (apps.usuarios.services.querysets)
    y sus servicios de negocio.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.portal"
    verbose_name = "Portal"
