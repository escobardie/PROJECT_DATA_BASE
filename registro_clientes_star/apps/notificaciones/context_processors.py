def notificaciones(request):
    """Cantidad de avisos sin leer, para la campana del portal."""

    usuario = getattr(request, "user", None)
    if not (usuario and usuario.is_authenticated and request.path.startswith("/app/")):
        return {}

    from .servicios import sin_leer

    return {"notificaciones_sin_leer": sin_leer(usuario).count()}
