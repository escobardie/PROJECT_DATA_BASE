"""
Tareas para correr una vez por día (cron o Programador de tareas):

1. Abre el período de vacaciones vigente para quien no lo tenga
   (desde el 1 de octubre abre el nuevo).
2. Manda los avisos diarios: OT atrasadas, OT con técnicos que no
   estarán disponibles y documentación vencida o por vencer.

Se puede correr más de una vez: no repite períodos ni avisos.

    python manage.py tareas_diarias
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.notificaciones.eventos import avisos_diarios


class Command(BaseCommand):
    help = "Abre el período de vacaciones vigente y manda los avisos diarios."

    def handle(self, *args, **opciones):
        call_command("abrir_periodo_vacaciones", stdout=self.stdout, stderr=self.stderr)

        creados = avisos_diarios()
        self.stdout.write(
            f"Avisos: {creados['atrasadas']} por OT atrasadas, "
            f"{creados['no_disponibles']} por técnicos no disponibles, "
            f"{creados['documentos']} por documentación."
        )
