"""
Exportación a CSV de los listados del portal.

Exporta exactamente lo que muestra el listado: mismo alcance
por rol y mismos filtros (estado, búsqueda, alerta, técnico,
sucursal), sin paginar.

El archivo sale pensado para abrirse con Excel en castellano:
UTF-8 con BOM, separador ";" y decimales con coma.
"""

import csv
from datetime import datetime
from decimal import Decimal

from django.http import StreamingHttpResponse
from django.utils import timezone

from apps.usuarios.services.permisos import puede_ver_costos_proyecto
from apps.usuarios.services.roles import tiene_acceso_global


def puede_exportar(usuario) -> bool:
    """
    Superadmin, gerencia y auditoría. No hay un permiso propio
    de exportación: se usa el acceso global, que es el que ya
    les da alcance sobre todos los registros.
    """

    return bool(usuario and usuario.is_active and tiene_acceso_global(usuario))


def valor_csv(valor) -> str:
    if valor is None or valor == "":
        return ""
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, datetime):
        return timezone.localtime(valor).strftime("%d/%m/%Y %H:%M")
    if hasattr(valor, "strftime"):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, Decimal):
        return f"{valor:.2f}".replace(".", ",")
    if hasattr(valor, "get_full_name"):
        return valor.get_full_name() or valor.email
    return str(valor)


class _Eco:
    """Archivo falso para csv.writer: devuelve lo que se escribe."""

    def write(self, valor):
        return valor


def respuesta_csv(nombre: str, columnas, objetos) -> StreamingHttpResponse:
    """
    ``columnas``: lista de (encabezado, función(objeto) -> valor).
    Se transmite por partes para no cargar todo en memoria.
    """

    escritor = csv.writer(_Eco(), delimiter=";")

    def filas():
        yield "﻿"  # BOM: Excel reconoce los acentos.
        yield escritor.writerow([titulo for titulo, _ in columnas])
        for objeto in objetos:
            yield escritor.writerow([valor_csv(obtener(objeto)) for _, obtener in columnas])

    fecha = timezone.localdate().strftime("%Y%m%d")
    respuesta = StreamingHttpResponse(filas(), content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}-{fecha}.csv"'
    return respuesta


# ======================================================
# COLUMNAS POR LISTADO
# ======================================================

def _cliente(sucursal):
    return sucursal.cuenta_cliente if sucursal else ""


def _tecnicos(orden):
    asignaciones = getattr(orden, "tecnicos_activos", None)
    if asignaciones is None:
        return ""
    return ", ".join(
        f"{a.tecnico.get_full_name()}{' (principal)' if a.es_principal else ''}"
        for a in asignaciones
    )


def columnas_ot(usuario):
    return [
        ("Código", lambda o: o.codigo),
        ("Tipo", lambda o: o.get_tipo_display()),
        ("Título", lambda o: o.titulo),
        ("Estado", lambda o: o.get_estado_display()),
        ("Prioridad", lambda o: o.get_prioridad_display()),
        ("Cliente", lambda o: _cliente(o.sucursal)),
        ("Sucursal", lambda o: o.sucursal.nombre if o.sucursal else ""),
        ("Proyecto", lambda o: o.proyecto.codigo if o.proyecto else ""),
        ("Técnicos", _tecnicos),
        ("Responsable", lambda o: o.responsable),
        ("Creada", lambda o: o.created_at),
        ("Programada", lambda o: o.fecha_programada),
        ("Inicio", lambda o: o.fecha_inicio),
        ("Finalización", lambda o: o.fecha_finalizacion),
        ("Facturación", lambda o: o.fecha_facturacion),
        ("Cobro", lambda o: o.fecha_cobro),
    ]


def columnas_instalacion(usuario):
    return [
        ("Código", lambda i: i.codigo),
        ("OT", lambda i: i.orden_trabajo.codigo),
        ("Título", lambda i: i.orden_trabajo.titulo),
        ("Estado", lambda i: i.get_estado_display()),
        ("Cliente", lambda i: _cliente(i.orden_trabajo.sucursal)),
        ("Sucursal", lambda i: i.orden_trabajo.sucursal.nombre if i.orden_trabajo.sucursal else ""),
        ("Programada", lambda i: i.fecha_programada),
        ("Inicio", lambda i: i.fecha_inicio),
        ("Finalización", lambda i: i.fecha_finalizacion),
        ("Conformidad", lambda i: i.fecha_conformidad),
        ("Recibido por", lambda i: i.recibido_por),
    ]


def columnas_proyecto(usuario):
    columnas = [
        ("Código", lambda p: p.codigo),
        ("Nombre", lambda p: p.nombre),
        ("Estado", lambda p: p.get_estado_display()),
        ("Respuesta del cliente", lambda p: p.get_respuesta_cliente_display()),
        ("Prioridad", lambda p: p.get_prioridad_display()),
        ("Cliente", lambda p: _cliente(p.sucursal)),
        ("Sucursal", lambda p: p.sucursal.nombre),
        ("Responsable", lambda p: p.responsable),
        ("Creación", lambda p: p.fecha_creacion),
        ("Recepción", lambda p: p.fecha_recepcion_solicitud),
        ("Planificada", lambda p: p.fecha_planificada),
        ("Envío al cliente", lambda p: p.fecha_envio_cliente),
        ("Respuesta", lambda p: p.fecha_respuesta_cliente),
        ("Inicio", lambda p: p.fecha_inicio),
        ("Finalización", lambda p: p.fecha_finalizacion),
    ]

    # Importes: con la misma regla que la pantalla.
    if puede_ver_costos_proyecto(usuario):
        columnas += [
            ("Moneda", lambda p: p.moneda),
            ("Subtotal", lambda p: p.subtotal),
            ("Descuentos", lambda p: p.descuento_total),
            ("Impuestos", lambda p: p.impuestos),
            ("Total", lambda p: p.total),
        ]

    return columnas


def columnas_presupuesto_telecom(usuario):
    return [
        ("Código", lambda p: p.codigo),
        ("Remito", lambda p: p.remito),
        ("WO", lambda p: p.codigo_wo),
        ("Tipo de trabajo", lambda p: p.get_tipo_trabajo_display()),
        ("Estado", lambda p: p.get_estado_display()),
        ("Sucursal", lambda p: p.sucursal.nombre),
        ("Sitio de obra", lambda p: p.sitio_obra),
        ("Zona", lambda p: p.zona),
        ("Solicitud", lambda p: p.fecha_solicitud),
        ("Inicio previsto", lambda p: p.fecha_inicio_prevista),
        ("Días estimados", lambda p: p.dias_estimados),
        ("Mano de obra ARS", lambda p: p.subtotal_mano_obra),
        ("Factor de zona", lambda p: p.factor_multiplicador_zona),
        ("Factor de recargo", lambda p: p.factor_recargo),
        ("Mano de obra ajustada ARS", lambda p: p.total_mano_obra_ajustado),
        ("Materiales USD", lambda p: p.subtotal_materiales),
    ]


def columnas_remito(usuario):
    return [
        ("Número", lambda r: r.numero_completo),
        ("Código", lambda r: r.codigo),
        ("Estado", lambda r: r.get_estado_display()),
        ("Fecha", lambda r: r.fecha),
        ("Cliente", lambda r: _cliente(r.sucursal)),
        ("Sucursal", lambda r: r.sucursal.nombre),
        ("Referencia", lambda r: r.referencia),
        ("Generado desde", lambda r: r.documento_origen.codigo if r.documento_origen else ""),
        ("Emitido el", lambda r: r.fecha_emision),
        ("Emitido por", lambda r: r.usuario_emision),
        ("Entregado el", lambda r: r.fecha_entrega),
        ("Recibido por", lambda r: r.recibido_por),
        ("Última novedad", lambda r: r.ultima_novedad),
    ]
