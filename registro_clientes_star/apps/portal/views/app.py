"""
Portal instalable en el celular (aplicación web progresiva).

- manifest.webmanifest: nombre, colores e íconos para "Agregar a
  la pantalla de inicio".
- sw.js: service worker con alcance /app/. No guarda páginas del
  portal (tienen datos de cada usuario): solo la página "sin
  conexión" y los estilos, para mostrar un aviso claro si se pierde
  la señal.
"""

import json

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.generic import TemplateView

from ..context_processors import version_estaticos
from ..mixins import PortalAccesoMixin



@cache_control(max_age=3600)
def manifiesto(request):
    datos = {
        "name": "Star · Portal",
        "short_name": "Star",
        "description": "Órdenes de trabajo, agenda e instalaciones.",
        "lang": "es-AR",
        "start_url": reverse("portal:inicio"),
        "scope": reverse("portal:inicio"),
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#f5f7fb",
        "theme_color": "#1d4ed8",
        "icons": [
            {"src": static("portal/iconos/icono-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("portal/iconos/icono-512.png"), "sizes": "512x512", "type": "image/png"},
            {
                "src": static("portal/iconos/icono-maskable-512.png"), "sizes": "512x512",
                "type": "image/png", "purpose": "maskable",
            },
        ],
        "shortcuts": [
            {"name": "Órdenes de trabajo", "url": reverse("portal:ot_lista")},
            {"name": "Agenda", "url": reverse("portal:agenda")},
        ],
    }
    return HttpResponse(
        json.dumps(datos, ensure_ascii=False), content_type="application/manifest+json; charset=utf-8",
    )


SERVICE_WORKER = """
const CACHE = "%(cache)s";
const SIN_CONEXION = "%(sin_conexion)s";
const PRECARGA = [SIN_CONEXION, %(estaticos)s];

self.addEventListener("install", (evento) => {
  evento.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(PRECARGA)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil(
    caches.keys()
      .then((claves) => Promise.all(claves.filter((c) => c !== CACHE).map((c) => caches.delete(c))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (evento) => {
  const pedido = evento.request;
  if (pedido.method !== "GET") return;
  // Páginas: siempre de la red; sin señal, el aviso.
  if (pedido.mode === "navigate") {
    evento.respondWith(fetch(pedido).catch(() => caches.match(SIN_CONEXION)));
    return;
  }
  // Estilos e íconos precargados: de la red, o de la copia si no hay señal.
  if (PRECARGA.includes(new URL(pedido.url).pathname)) {
    evento.respondWith(fetch(pedido).catch(() => caches.match(pedido, { ignoreSearch: true })));
  }
});
"""


def service_worker(request):
    estaticos = [
        static("portal/css/portal.css"),
        static("portal/iconos/icono-192.png"),
    ]
    codigo = SERVICE_WORKER % {
        "cache": f"star-portal-{version_estaticos()}",
        "sin_conexion": reverse("portal:sin_conexion"),
        "estaticos": ", ".join(json.dumps(url) for url in estaticos),
    }
    respuesta = HttpResponse(codigo, content_type="text/javascript; charset=utf-8")
    respuesta["Cache-Control"] = "no-cache"
    respuesta["Service-Worker-Allowed"] = reverse("portal:inicio")
    return respuesta


def sin_conexion(request):
    return render(request, "portal/sin_conexion.html")



class CacheView(PortalAccesoMixin, TemplateView):
    """
    /app/cache/: borra lo que el navegador guardó del portal.

    El botón hace dos cosas:
    - en el navegador (portal.js), borra las copias del service
      worker y lo da de baja;
    - el servidor responde con Clear-Site-Data, que le pide al
      navegador vaciar su caché y su almacenamiento para este
      sitio. No borra las cookies, así que la sesión sigue abierta.

    Al volver a cargar cualquier página del portal, el navegador
    descarga de nuevo estilos y scripts, y el service worker se
    instala solo.
    """

    template_name = "portal/cache.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["version"] = version_estaticos()[:8]
        return contexto

    def post(self, request, *args, **kwargs):
        messages.success(
            request,
            "Listo: se borró el caché del portal en este navegador. "
            "Las páginas ya se cargan con la última versión.",
        )
        respuesta = redirect("portal:cache")
        respuesta["Clear-Site-Data"] = '"cache", "storage"'
        return respuesta
