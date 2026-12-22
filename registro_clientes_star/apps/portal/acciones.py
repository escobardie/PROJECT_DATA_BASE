"""
Acciones de estado del portal (OT, instalación y proyecto).

Cada acción reúne:

- la regla ``puede_*`` de apps.usuarios.permissions que decide
  si el usuario puede ejecutarla sobre ese objeto;
- el formulario con los datos que pide (o ninguno);
- la llamada al servicio de negocio que hace la transición.

Es el mismo patrón que usan las vistas del admin
(regla → servicio → mensaje), escrito una sola vez para
todas las acciones.
"""

from collections.abc import Callable
from dataclasses import dataclass

from django import forms

from apps.instalacion.services import (
    cancelar_instalacion,
    cargar_dispositivos_desde_proyecto,
    finalizar_instalacion,
    iniciar_instalacion,
    programar_instalacion,
    registrar_conformidad_instalacion,
)
from apps.orden_trabajo.services import (
    cancelar_orden_trabajo,
    crear_instalacion_desde_ot,
    finalizar_orden_trabajo,
    iniciar_orden_trabajo,
    pausar_orden_trabajo,
    programar_orden_trabajo,
    reanudar_orden_trabajo,
    registrar_aceptacion_cliente,
    registrar_cobro_ot,
    registrar_envio_cliente,
    registrar_facturacion_ot,
    registrar_recepcion_solicitud,
    registrar_rechazo_cliente,
)
from apps.proyecto.services.estado import (
    cancelar_proyecto,
    finalizar_proyecto,
    recotizar_proyecto,
    planificar_proyecto,
    registrar_aceptacion_proyecto,
    registrar_envio_proyecto,
    registrar_recepcion_proyecto,
    registrar_rechazo_proyecto,
)
from apps.proyecto.services.orden_trabajo import (
    crear_orden_trabajo_desde_proyecto,
    tipo_ot_sugerido,
)
from apps.usuarios.permissions import (
    puede_cancelar_instalacion_concreta,
    puede_cancelar_ot,
    puede_cancelar_proyecto,
    puede_cobrar_ot,
    puede_recotizar_proyecto,
    puede_facturar_ot,
    puede_crear_instalacion_desde_ot,
    puede_finalizar_instalacion_concreta,
    puede_finalizar_ot,
    puede_finalizar_proyecto,
    puede_generar_ot_desde_proyecto,
    puede_planificar_proyecto,
    puede_registrar_aceptacion_proyecto,
    puede_registrar_envio_proyecto,
    puede_registrar_recepcion_proyecto,
    puede_registrar_rechazo_proyecto,
    puede_iniciar_instalacion_concreta,
    puede_iniciar_ot,
    puede_pausar_ot,
    puede_programar_instalacion_concreta,
    puede_programar_ot,
    puede_reanudar_ot,
    puede_registrar_aceptacion_ot,
    puede_registrar_conformidad_instalacion,
    puede_registrar_envio_ot,
    puede_registrar_recepcion_ot,
    puede_registrar_rechazo_ot,
)

from .reglas import (
    puede_accion_remito,
    puede_accion_telecom,
    puede_cargar_dispositivos_proyecto,
)
from .forms import (
    FinalizarOrdenForm,
    ConformidadForm,
    EntregaRemitoForm,
    CrearInstalacionForm,
    FechaOpcionalForm,
    FinalizarProyectoForm,
    GenerarOrdenForm,
    MotivoAnulacionForm,
    MotivoCancelacionForm,
    MotivoRechazoForm,
    PlanificarProyectoForm,
    ProgramarInstalacionForm,
    ProgramarOrdenForm,
)


@dataclass(frozen=True)
class Accion:
    clave: str
    etiqueta: str
    regla: Callable[[object, object], bool]
    # ejecutar(usuario, objeto, datos_del_formulario)
    ejecutar: Callable[[object, object, dict], object]
    mensaje: str
    formulario: type[forms.Form] | None = None
    # Texto de confirmación antes de enviar (acciones delicadas).
    confirmar: str = ""
    # "primario", "secundario" o "peligro".
    estilo: str = "primario"
    # Valores iniciales del formulario según el objeto.
    iniciales: Callable[[object], dict] | None = None


# ======================================================
# ÓRDENES DE TRABAJO
# ======================================================

def _finalizar_ot(usuario, ot, datos):
    """
    Finaliza la OT y, si quien recibe firmó en la pantalla, guarda
    la firma como archivo de la OT (o deja una novedad con el nombre
    si no firmó). Todo junto: si algo falla, la OT no se finaliza.
    """

    from django.db import transaction

    from apps.orden_trabajo.services.archivo import adjuntar_archivo_ot
    from apps.orden_trabajo.services.seguimiento import registrar_seguimiento_ot

    recibido_por = (datos.get("recibido_por") or "").strip()
    firma = datos.get("firma")

    with transaction.atomic():
        if firma:
            firma.name = f"conformidad-{ot.codigo or ot.pk}.png"
            adjuntar_archivo_ot(
                orden_trabajo=ot,
                usuario=usuario,
                archivo=firma,
                descripcion=f"Firma de conformidad de {recibido_por}",
            )
        elif recibido_por:
            registrar_seguimiento_ot(
                orden_trabajo=ot,
                usuario=usuario,
                comentario=f"Trabajo recibido por {recibido_por} (sin firma).",
            )
        return finalizar_orden_trabajo(orden_trabajo=ot, usuario=usuario, fecha=datos.get("fecha"))


ACCIONES_OT = {
    accion.clave: accion
    for accion in (
        # Circuito con el cliente (mismo orden que el admin).
        Accion(
            clave="recepcion",
            etiqueta="Registrar recepción",
            regla=puede_registrar_recepcion_ot,
            ejecutar=lambda usuario, ot, datos: registrar_recepcion_solicitud(
                orden_trabajo=ot,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Recepción de la solicitud registrada.",
            formulario=FechaOpcionalForm,
            estilo="secundario",
        ),
        Accion(
            clave="programar",
            etiqueta="Programar",
            regla=puede_programar_ot,
            ejecutar=lambda usuario, ot, datos: programar_orden_trabajo(
                orden_trabajo=ot,
                fecha_programada=datos["fecha_programada"],
            ),
            mensaje="Orden programada.",
            formulario=ProgramarOrdenForm,
            estilo="secundario",
        ),
        Accion(
            clave="envio",
            etiqueta="Registrar envío al cliente",
            regla=puede_registrar_envio_ot,
            ejecutar=lambda usuario, ot, datos: registrar_envio_cliente(
                orden_trabajo=ot,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Envío al cliente registrado.",
            formulario=FechaOpcionalForm,
            estilo="secundario",
        ),
        Accion(
            clave="aceptacion",
            etiqueta="Registrar aceptación",
            regla=puede_registrar_aceptacion_ot,
            ejecutar=lambda usuario, ot, datos: registrar_aceptacion_cliente(
                orden_trabajo=ot,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Aceptación del cliente registrada.",
            formulario=FechaOpcionalForm,
        ),
        Accion(
            clave="rechazo",
            etiqueta="Registrar rechazo",
            regla=puede_registrar_rechazo_ot,
            ejecutar=lambda usuario, ot, datos: registrar_rechazo_cliente(
                orden_trabajo=ot,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Rechazo del cliente registrado.",
            formulario=FechaOpcionalForm,
            confirmar="¿Registrar que el cliente rechazó la propuesta?",
            estilo="peligro",
        ),
        Accion(
            clave="iniciar",
            etiqueta="Iniciar trabajo",
            regla=puede_iniciar_ot,
            ejecutar=lambda usuario, ot, datos: iniciar_orden_trabajo(
                orden_trabajo=ot,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Orden iniciada.",
            formulario=FechaOpcionalForm,
        ),
        Accion(
            clave="pausar",
            etiqueta="Pausar",
            regla=puede_pausar_ot,
            ejecutar=lambda usuario, ot, datos: pausar_orden_trabajo(
                orden_trabajo=ot,
                usuario=usuario,
            ),
            mensaje="Orden pausada.",
            estilo="secundario",
        ),
        Accion(
            clave="reanudar",
            etiqueta="Reanudar",
            regla=puede_reanudar_ot,
            ejecutar=lambda usuario, ot, datos: reanudar_orden_trabajo(
                orden_trabajo=ot,
                usuario=usuario,
            ),
            mensaje="Orden reanudada.",
        ),
        Accion(
            clave="crear_instalacion",
            etiqueta="Generar instalación",
            regla=puede_crear_instalacion_desde_ot,
            ejecutar=lambda usuario, ot, datos: crear_instalacion_desde_ot(
                orden_trabajo=ot,
                fecha_programada=datos["fecha_programada"],
            ),
            mensaje="Instalación generada.",
            formulario=CrearInstalacionForm,
        ),
        Accion(
            clave="finalizar",
            etiqueta="Finalizar orden",
            regla=puede_finalizar_ot,
            ejecutar=lambda usuario, ot, datos: _finalizar_ot(usuario, ot, datos),
            mensaje="Orden finalizada.",
            formulario=FinalizarOrdenForm,
            confirmar="¿Finalizar la orden? Después no se puede reabrir.",
        ),
        # Facturación y cobro: solo la trazabilidad en la OT.
        # La factura en sí es de la app Facturación.
        Accion(
            clave="facturar",
            etiqueta="Registrar facturación",
            regla=puede_facturar_ot,
            ejecutar=lambda usuario, ot, datos: registrar_facturacion_ot(
                orden_trabajo=ot,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Facturación registrada.",
            formulario=FechaOpcionalForm,
            estilo="secundario",
        ),
        Accion(
            clave="cobrar",
            etiqueta="Registrar cobro",
            regla=puede_cobrar_ot,
            ejecutar=lambda usuario, ot, datos: registrar_cobro_ot(
                orden_trabajo=ot,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Cobro registrado.",
            formulario=FechaOpcionalForm,
            estilo="secundario",
        ),
        Accion(
            clave="cancelar",
            etiqueta="Cancelar orden",
            regla=puede_cancelar_ot,
            ejecutar=lambda usuario, ot, datos: cancelar_orden_trabajo(
                orden_trabajo=ot,
                usuario=usuario,
                motivo=datos["motivo"],
            ),
            mensaje="Orden cancelada.",
            formulario=MotivoCancelacionForm,
            confirmar=(
                "¿Cancelar la orden? Si tiene una instalación sin terminar, "
                "se cancela con ella. No se puede deshacer."
            ),
            estilo="peligro",
        ),
    )
}


# ======================================================
# INSTALACIONES
# ======================================================

ACCIONES_INSTALACION = {
    accion.clave: accion
    for accion in (
        Accion(
            clave="cargar_dispositivos",
            etiqueta="Cargar equipos del proyecto",
            regla=puede_cargar_dispositivos_proyecto,
            ejecutar=lambda usuario, inst, datos: cargar_dispositivos_desde_proyecto(
                instalacion=inst,
            ),
            mensaje="Equipos cargados desde el proyecto.",
            estilo="secundario",
        ),
        Accion(
            clave="programar",
            etiqueta="Programar",
            regla=puede_programar_instalacion_concreta,
            ejecutar=lambda usuario, inst, datos: programar_instalacion(
                instalacion=inst,
                fecha_programada=datos["fecha_programada"],
            ),
            mensaje="Instalación programada.",
            formulario=ProgramarInstalacionForm,
            estilo="secundario",
        ),
        Accion(
            clave="iniciar",
            etiqueta="Iniciar instalación",
            regla=puede_iniciar_instalacion_concreta,
            ejecutar=lambda usuario, inst, datos: iniciar_instalacion(
                instalacion=inst,
                fecha=datos.get("fecha"),
            ),
            mensaje="Instalación iniciada.",
            formulario=FechaOpcionalForm,
        ),
        Accion(
            clave="finalizar",
            etiqueta="Finalizar instalación",
            regla=puede_finalizar_instalacion_concreta,
            ejecutar=lambda usuario, inst, datos: finalizar_instalacion(
                instalacion=inst,
                fecha=datos.get("fecha"),
            ),
            mensaje="Instalación finalizada.",
            formulario=FechaOpcionalForm,
            confirmar="¿Finalizar la instalación?",
        ),
        Accion(
            clave="conformidad",
            etiqueta="Registrar conformidad",
            regla=puede_registrar_conformidad_instalacion,
            ejecutar=lambda usuario, inst, datos: registrar_conformidad_instalacion(
                instalacion=inst,
                usuario=usuario,
                recibido_por=datos["recibido_por"],
                fecha=datos.get("fecha"),
                observaciones=datos.get("observaciones", ""),
                firma=datos.get("firma"),
            ),
            mensaje="Conformidad registrada.",
            formulario=ConformidadForm,
        ),
        Accion(
            clave="cancelar",
            etiqueta="Cancelar instalación",
            regla=puede_cancelar_instalacion_concreta,
            ejecutar=lambda usuario, inst, datos: cancelar_instalacion(
                instalacion=inst,
            ),
            mensaje="Instalación cancelada.",
            confirmar="¿Cancelar la instalación? No se puede deshacer.",
            estilo="peligro",
        ),
    )
}


# ======================================================
# PROYECTOS
# ======================================================

ACCIONES_PROYECTO = {
    accion.clave: accion
    for accion in (
        Accion(
            clave="recepcion",
            etiqueta="Registrar recepción de la solicitud",
            regla=puede_registrar_recepcion_proyecto,
            ejecutar=lambda usuario, proyecto, datos: registrar_recepcion_proyecto(
                proyecto=proyecto,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Recepción de la solicitud registrada.",
            formulario=FechaOpcionalForm,
        ),
        Accion(
            clave="planificar",
            etiqueta="Planificar",
            regla=puede_planificar_proyecto,
            ejecutar=lambda usuario, proyecto, datos: planificar_proyecto(
                proyecto=proyecto,
                fecha_planificada=datos["fecha_planificada"],
            ),
            mensaje="Proyecto planificado.",
            formulario=PlanificarProyectoForm,
        ),
        Accion(
            clave="envio",
            etiqueta="Registrar envío al cliente",
            regla=puede_registrar_envio_proyecto,
            ejecutar=lambda usuario, proyecto, datos: registrar_envio_proyecto(
                proyecto=proyecto,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Envío al cliente registrado.",
            formulario=FechaOpcionalForm,
        ),
        Accion(
            clave="aceptacion",
            etiqueta="El cliente aceptó",
            regla=puede_registrar_aceptacion_proyecto,
            ejecutar=lambda usuario, proyecto, datos: registrar_aceptacion_proyecto(
                proyecto=proyecto,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Aceptación del cliente registrada.",
            formulario=FechaOpcionalForm,
        ),
        Accion(
            clave="rechazo",
            etiqueta="El cliente rechazó",
            regla=puede_registrar_rechazo_proyecto,
            ejecutar=lambda usuario, proyecto, datos: registrar_rechazo_proyecto(
                proyecto=proyecto,
                usuario=usuario,
                fecha=datos.get("fecha"),
            ),
            mensaje="Rechazo del cliente registrado. Podés recotizarlo o cancelarlo.",
            formulario=FechaOpcionalForm,
            confirmar="¿Registrar que el cliente rechazó el proyecto?",
            estilo="peligro",
        ),
        Accion(
            clave="recotizar",
            etiqueta="Recotizar",
            regla=puede_recotizar_proyecto,
            ejecutar=lambda usuario, proyecto, datos: recotizar_proyecto(
                proyecto=proyecto,
                usuario=usuario,
            ),
            mensaje=(
                "Proyecto reabierto para recotizar: corregí los ítems "
                "y registrá el nuevo envío al cliente."
            ),
            confirmar=(
                "¿Reabrir el proyecto para corregir el presupuesto? "
                "El rechazo queda anotado en las observaciones."
            ),
        ),
        Accion(
            clave="generar_ot",
            etiqueta="Generar orden de trabajo",
            regla=puede_generar_ot_desde_proyecto,
            ejecutar=lambda usuario, proyecto, datos: crear_orden_trabajo_desde_proyecto(
                proyecto=proyecto,
                tipo=datos["tipo"],
            ),
            formulario=GenerarOrdenForm,
            iniciales=lambda proyecto: {"tipo": tipo_ot_sugerido(proyecto) or ""},
            mensaje="Orden de trabajo generada. Programala desde su ficha.",
            confirmar="¿Generar una nueva orden de trabajo para este proyecto?",
        ),
        Accion(
            clave="finalizar",
            etiqueta="Finalizar proyecto",
            regla=puede_finalizar_proyecto,
            ejecutar=lambda usuario, proyecto, datos: finalizar_proyecto(
                proyecto=proyecto,
                fecha_finalizacion=datos.get("fecha_finalizacion"),
            ),
            mensaje="Proyecto finalizado.",
            formulario=FinalizarProyectoForm,
            confirmar="¿Finalizar el proyecto?",
        ),
        Accion(
            clave="cancelar",
            etiqueta="Cancelar proyecto",
            regla=puede_cancelar_proyecto,
            ejecutar=lambda usuario, proyecto, datos: cancelar_proyecto(
                proyecto=proyecto,
                usuario=usuario,
                motivo=datos["motivo"],
            ),
            mensaje="Proyecto cancelado.",
            formulario=MotivoCancelacionForm,
            confirmar=(
                "¿Cancelar el proyecto? Se cancelan también sus órdenes "
                "que todavía no empezaron. No se puede deshacer."
            ),
            estilo="peligro",
        ),
    )
}


# ======================================================
# PRESUPUESTO TELECOM
# ======================================================
# Mismos servicios que los botones del admin
# (apps/telecom/services/estado.py).

def _telecom(nombre):
    def ejecutar(usuario, presupuesto, datos):
        from apps.telecom.services import estado as circuito

        funcion = getattr(circuito, nombre)
        if nombre in ("rechazar_presupuesto", "cancelar_presupuesto"):
            return funcion(presupuesto=presupuesto, usuario=usuario, motivo=datos.get("motivo", ""))
        return funcion(presupuesto=presupuesto, usuario=usuario)

    return ejecutar


ACCIONES_TELECOM = {
    accion.clave: accion
    for accion in (
        Accion(
            clave="enviar",
            etiqueta="Enviar al cliente",
            regla=puede_accion_telecom("enviar"),
            ejecutar=_telecom("enviar_presupuesto"),
            mensaje="Presupuesto enviado al cliente.",
            confirmar="¿Marcar el presupuesto como enviado? Las líneas quedan fijas.",
        ),
        Accion(
            clave="aprobar",
            etiqueta="Registrar aprobación",
            regla=puede_accion_telecom("aprobar"),
            ejecutar=_telecom("aprobar_presupuesto"),
            mensaje="Presupuesto aprobado.",
        ),
        Accion(
            clave="rechazar",
            etiqueta="Registrar rechazo",
            regla=puede_accion_telecom("rechazar"),
            ejecutar=_telecom("rechazar_presupuesto"),
            mensaje="Presupuesto rechazado. Podés volverlo a borrador para recotizarlo.",
            formulario=MotivoRechazoForm,
            estilo="secundario",
        ),
        Accion(
            clave="generar_ot",
            etiqueta="Generar OT",
            regla=puede_accion_telecom("generar_ot"),
            ejecutar=_telecom("generar_orden_trabajo"),
            mensaje="Orden de trabajo generada.",
            confirmar="¿Generar la orden de trabajo de este presupuesto?",
        ),
        Accion(
            clave="volver_a_borrador",
            etiqueta="Volver a borrador",
            regla=puede_accion_telecom("volver_a_borrador"),
            ejecutar=_telecom("volver_a_borrador"),
            mensaje="El presupuesto volvió a borrador: ya podés cambiar las líneas.",
            confirmar="¿Volver a borrador? Se borran el envío y la respuesta registrados.",
            estilo="secundario",
        ),
        Accion(
            clave="cancelar",
            etiqueta="Cancelar presupuesto",
            regla=puede_accion_telecom("cancelar"),
            ejecutar=_telecom("cancelar_presupuesto"),
            mensaje="Presupuesto cancelado.",
            formulario=MotivoCancelacionForm,
            confirmar="¿Cancelar el presupuesto? No se puede deshacer.",
            estilo="peligro",
        ),
    )
}


# ======================================================
# REMITOS
# ======================================================

def _emitir_remito(usuario, remito, datos):
    from apps.remito.services.estado import emitir_remito

    return emitir_remito(remito=remito, usuario=usuario)


def _anular_remito(usuario, remito, datos):
    from apps.remito.services.estado import anular_remito

    return anular_remito(remito=remito, usuario=usuario, motivo=datos["motivo"])


def _entregar_remito(usuario, remito, datos):
    from apps.remito.services.estado import entregar_remito

    return entregar_remito(
        remito=remito,
        usuario=usuario,
        recibido_por=datos["recibido_por"],
        fecha=datos["fecha"],
        observaciones=datos["observaciones"],
    )


def _deshacer_entrega_remito(usuario, remito, datos):
    from apps.remito.services.estado import deshacer_entrega

    return deshacer_entrega(remito=remito, usuario=usuario)


ACCIONES_REMITO = {
    accion.clave: accion
    for accion in (
        Accion(
            clave="emitir",
            etiqueta="Emitir remito",
            regla=puede_accion_remito("emitir"),
            ejecutar=_emitir_remito,
            mensaje="Remito emitido.",
            confirmar="¿Emitir el remito? Recibe su número y ya no se puede modificar.",
        ),
        Accion(
            clave="entregar",
            etiqueta="Registrar entrega",
            regla=puede_accion_remito("entregar"),
            ejecutar=_entregar_remito,
            mensaje="Entrega registrada.",
            formulario=EntregaRemitoForm,
        ),
        Accion(
            clave="deshacer_entrega",
            etiqueta="Deshacer entrega",
            regla=puede_accion_remito("deshacer_entrega"),
            ejecutar=_deshacer_entrega_remito,
            mensaje="El remito vuelve a estar emitido.",
            confirmar="¿Deshacer la entrega? El remito vuelve a Emitido.",
            estilo="secundario",
        ),
        Accion(
            clave="anular",
            etiqueta="Anular remito",
            regla=puede_accion_remito("anular"),
            ejecutar=_anular_remito,
            mensaje="Remito anulado.",
            formulario=MotivoAnulacionForm,
            confirmar="¿Anular el remito? No se puede deshacer.",
            estilo="peligro",
        ),
    )
}


def acciones_disponibles(usuario, objeto, registro) -> list[dict]:
    """
    Acciones que el usuario puede ejecutar ahora sobre el objeto,
    con su formulario vacío listo para mostrar.
    """

    return [
        {
            "accion": accion,
            "form": (
                accion.formulario(
                    prefix=accion.clave,
                    initial=accion.iniciales(objeto) if accion.iniciales else None,
                )
                if accion.formulario
                else None
            ),
        }
        for accion in registro.values()
        if accion.regla(usuario, objeto)
    ]
