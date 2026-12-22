"""/app/cache/: borrar lo que el navegador guardó del portal."""

from django.test import TestCase
from django.urls import reverse

from apps.common.testing import crear_roles, crear_usuario
from apps.usuarios.services.roles import ROL_TECNICOS

HOST = {"HTTP_HOST": "localhost"}


class CacheViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_roles()
        cls.tecnico = crear_usuario(rol=ROL_TECNICOS)

    def setUp(self):
        self.url = reverse("portal:cache")

    def test_pide_iniciar_sesion(self):
        respuesta = self.client.get(self.url, **HOST)
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse("login"), respuesta["Location"])

    def test_muestra_el_boton(self):
        self.client.force_login(self.tecnico)
        respuesta = self.client.get(self.url, **HOST)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "data-borrar-cache")
        self.assertContains(respuesta, "Borrar caché")

    def test_el_pie_de_cada_pagina_enlaza_a_cache(self):
        self.client.force_login(self.tecnico)
        respuesta = self.client.get(reverse("portal:inicio"), **HOST)
        self.assertContains(respuesta, f'href="{self.url}"')

    def test_borrar_pide_al_navegador_vaciar_cache_sin_cerrar_sesion(self):
        self.client.force_login(self.tecnico)
        respuesta = self.client.post(self.url, **HOST)
        self.assertRedirects(respuesta, self.url, fetch_redirect_response=False)
        self.assertEqual(respuesta["Clear-Site-Data"], '"cache", "storage"')
        self.assertNotIn("cookies", respuesta["Clear-Site-Data"])

        siguiente = self.client.get(self.url, **HOST)
        self.assertEqual(siguiente.status_code, 200)
        self.assertContains(siguiente, "se borró el caché")
