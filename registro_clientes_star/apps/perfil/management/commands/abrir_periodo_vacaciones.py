"""
Abre el período de vacaciones vigente para todo el personal.

El ciclo empieza el 1 de octubre. Se puede correr todos los días
(por ejemplo con cron o el Programador de tareas): si el período ya
está abierto para alguien no hace nada, así que desde el 1/10 abre
el nuevo y el resto del año solo completa a quienes se les cargó la
fecha de ingreso después.

    python manage.py abrir_periodo_vacaciones
    python manage.py abrir_periodo_vacaciones --anio 2026
"""

from django.core.management.base import BaseCommand, CommandError

from apps.perfil import vacaciones as vac
from apps.perfil.models import Perfil
from apps.perfil.permisos import personal_queryset


class Command(BaseCommand):
    help = "Abre el período de vacaciones vigente (ciclo de octubre) para todo el personal."

    def add_arguments(self, parser):
        parser.add_argument(
            "--anio", type=int,
            help="Período a abrir. Por defecto, el vigente según la fecha de hoy.",
        )

    def handle(self, *args, **opciones):
        vigente = vac.anio_vigente()
        anio = opciones["anio"] or vigente

        if anio > vigente:
            raise CommandError(
                f"El período {anio} se puede abrir a partir del "
                f"{vac.fecha_inicio_periodo(anio):%d/%m/%Y}."
            )

        usuarios = (
            personal_queryset().filter(is_active=True)
            .exclude(perfil__estado=Perfil.Estado.BAJA)
            .order_by("pk")
        )
        r = vac.abrir_periodo_para_todos(usuarios, anio, por=None)

        self.stdout.write(
            f"Período {anio}: abierto para {r['abiertos']} empleado(s); "
            f"{r['ya_tenian']} ya lo tenían; "
            f"{r['sin_fecha_ingreso']} sin fecha de ingreso cargada."
        )
        for detalle in r["otros"]:
            self.stderr.write(detalle)
