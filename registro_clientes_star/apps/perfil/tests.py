import shutil
import tempfile
from io import BytesIO

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.common.pdf import Columna, DocumentoPresupuesto, generar_presupuesto_pdf
from apps.common.testing import crear_usuario
from apps.perfil import servicios
from apps.perfil.models import Perfil
from apps.usuarios.services.roles import ROL_GERENCIA, ROL_TECNICOS

CLAVE = "clave-prueba-123"
MEDIA_PRUEBA = tempfile.mkdtemp()


def imagen(nombre="foto.png", tamanio=(900, 600), formato="PNG", color=(20, 40, 60, 255)):
    salida = BytesIO()
    Image.new("RGBA" if formato == "PNG" else "RGB", tamanio, color[:3] if formato != "PNG" else color).save(salida, format=formato)
    tipo = "image/png" if formato == "PNG" else "image/jpeg"
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type=tipo)


@override_settings(MEDIA_ROOT=MEDIA_PRUEBA)
class PerfilTestBase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_PRUEBA, ignore_errors=True)

    def setUp(self):
        self.usuario = crear_usuario(
            rol=ROL_TECNICOS, first_name="Ana", last_name="Gómez",
            telefono="11 5555-0000", cargo="Técnica",
        )
        self.client.force_login(self.usuario)

    def get(self, nombre, **kw):
        return self.client.get(reverse(nombre), HTTP_HOST="localhost", **kw)

    def post(self, nombre, datos, **kw):
        return self.client.post(reverse(nombre), datos, HTTP_HOST="localhost", **kw)


class AccesoTests(PerfilTestBase):
    def test_sin_sesion_va_al_login(self):
        self.client.logout()
        respuesta = self.get("perfil:datos")
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/login/", respuesta["Location"])

    def test_paginas_del_perfil(self):
        for nombre in ("perfil:datos", "perfil:firma", "perfil:contrasena"):
            with self.subTest(nombre):
                self.assertEqual(self.get(nombre).status_code, 200)

    def test_enlace_en_la_barra_del_portal(self):
        respuesta = self.get("portal:inicio")
        self.assertContains(respuesta, reverse("perfil:datos"))


class DatosTests(PerfilTestBase):
    def datos(self, **extra):
        return {"first_name": "Ana María", "last_name": "Gómez",
                "telefono": "11 4444-1111", "cargo": "Supervisora", **extra}

    def test_edita_sus_datos(self):
        respuesta = self.post("perfil:datos", self.datos())
        self.assertRedirects(respuesta, reverse("perfil:datos"), fetch_redirect_response=False)
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.first_name, "Ana María")
        self.assertEqual(self.usuario.cargo, "Supervisora")

    def test_no_puede_cambiar_correo_ni_permisos(self):
        email = self.usuario.email
        self.post("perfil:datos", self.datos(email="otro@prueba.test", is_superuser="on", is_staff=""))
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.email, email)
        self.assertFalse(self.usuario.is_superuser)
        self.assertTrue(self.usuario.is_staff)

    def test_nombre_obligatorio(self):
        respuesta = self.post("perfil:datos", self.datos(first_name=""))
        self.assertEqual(respuesta.status_code, 200)
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.first_name, "Ana")

    def test_foto_se_achica_y_se_puede_quitar(self):
        self.post("perfil:datos", self.datos(foto=imagen()))
        perfil = Perfil.objects.get(usuario=self.usuario)
        self.assertTrue(perfil.foto)
        with Image.open(perfil.foto.path) as guardada:
            self.assertLessEqual(max(guardada.size), servicios.LADO_MAXIMO_FOTO)
            self.assertEqual(guardada.format, "JPEG")
        ruta = perfil.foto.path

        respuesta = self.get("perfil:foto")
        self.assertEqual(respuesta.status_code, 200)
        respuesta.close()   # libera el archivo (en Windows no se podría borrar)

        self.post("perfil:datos", self.datos(quitar="1"))
        perfil.refresh_from_db()
        self.assertFalse(perfil.foto)
        self.assertFalse(Perfil.foto.field.storage.exists(ruta))
        self.assertEqual(self.get("perfil:foto").status_code, 404)

    def test_archivo_que_no_es_imagen(self):
        falso = SimpleUploadedFile("foto.png", b"no soy una imagen", content_type="image/png")
        respuesta = self.post("perfil:datos", self.datos(foto=falso))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Perfil.objects.get(usuario=self.usuario).foto)

    def test_cada_uno_ve_solo_su_foto(self):
        self.post("perfil:datos", self.datos(foto=imagen()))
        otro = crear_usuario(rol=ROL_GERENCIA)
        self.client.force_login(otro)
        self.assertEqual(self.get("perfil:foto").status_code, 404)


class ContrasenaTests(PerfilTestBase):
    def test_cambia_la_contrasena_y_sigue_logueado(self):
        nueva = "Otra-Clave-Segura-2026"
        respuesta = self.post("perfil:contrasena", {
            "old_password": CLAVE, "new_password1": nueva, "new_password2": nueva,
        })
        self.assertRedirects(respuesta, reverse("perfil:datos"), fetch_redirect_response=False)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(nueva))
        self.assertEqual(self.get("perfil:datos").status_code, 200)

    def test_contrasena_actual_incorrecta(self):
        respuesta = self.post("perfil:contrasena", {
            "old_password": "equivocada", "new_password1": "Otra-Clave-Segura-2026",
            "new_password2": "Otra-Clave-Segura-2026",
        })
        self.assertEqual(respuesta.status_code, 200)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(CLAVE))


class FirmaTests(PerfilTestBase):
    def test_texto_por_defecto(self):
        firma = servicios.datos_firma(self.usuario)
        self.assertEqual(
            firma["texto"].splitlines(),
            ["Ana Gómez", "Técnica", f"Tel. 11 5555-0000 – {self.usuario.email}"],
        )
        self.assertIsNone(firma["imagen"])

    def test_guarda_texto_e_imagen(self):
        self.post("perfil:firma", {"firma_texto": "  Ing. Ana Gómez\nJefa de obra  ",
                                   "firma_imagen": imagen("firma.png", (2400, 800))})
        perfil = Perfil.objects.get(usuario=self.usuario)
        self.assertEqual(perfil.firma_texto, "Ing. Ana Gómez\nJefa de obra")
        with Image.open(perfil.firma_imagen.path) as guardada:
            self.assertEqual(guardada.format, "PNG")
            self.assertLessEqual(max(guardada.size), servicios.LADO_MAXIMO_FIRMA)

        firma = servicios.datos_firma(self.usuario)
        self.assertEqual(firma["texto"], "Ing. Ana Gómez\nJefa de obra")
        self.assertEqual(firma["imagen"], perfil.firma_imagen.path)

    def test_firma_en_el_pdf(self):
        self.post("perfil:firma", {"firma_texto": "", "firma_imagen": imagen("firma.png")})
        doc = DocumentoPresupuesto(
            codigo="P-1", fecha=None, columnas=[Columna("Detalle", 1)],
            filas=[["Algo"]], totales=[], firma=servicios.datos_firma(self.usuario),
        )
        contenido = generar_presupuesto_pdf(doc)
        self.assertTrue(contenido.startswith(b"%PDF"))
        self.assertIn(b"/Subtype /Image", contenido)

    def test_imagen_borrada_no_rompe_el_pdf(self):
        doc = DocumentoPresupuesto(
            codigo="P-1", fecha=None, columnas=[Columna("Detalle", 1)], filas=[["Algo"]],
            totales=[], firma={"texto": "Ana", "imagen": "/no/existe.png"},
        )
        self.assertTrue(generar_presupuesto_pdf(doc).startswith(b"%PDF"))


# ======================================================
# VACACIONES: REGLAS
# ======================================================

from datetime import date, timedelta  # noqa: E402

from django.core.exceptions import ValidationError  # noqa: E402
from django.utils import timezone  # noqa: E402

from apps.common.testing import crear_orden_trabajo, crear_proyecto  # noqa: E402
from apps.perfil import vacaciones as vac  # noqa: E402
from apps.perfil.models import DocumentoPersonal, PeriodoVacaciones, RegistroIngreso, SolicitudVacaciones  # noqa: E402


class ReglaVacacionesTests(TestCase):
    def test_escala_por_antiguedad(self):
        casos = [
            (date(2025, 3, 1), 14),     # 1 año
            (date(2021, 12, 31), 14),   # justo 5 años al 31/12: "hasta 5"
            (date(2021, 12, 30), 21),   # más de 5
            (date(2016, 12, 31), 21),   # justo 10
            (date(2016, 6, 1), 28),     # más de 10
            (date(2006, 12, 31), 28),   # justo 20
            (date(2006, 1, 1), 35),     # más de 20
        ]
        for ingreso, dias in casos:
            with self.subTest(ingreso=ingreso):
                self.assertEqual(vac.dias_por_antiguedad(ingreso, 2026), dias)

    def test_ingreso_en_el_segundo_semestre(self):
        # 03/08/2026 al 31/12/2026: 109 días hábiles (lun-vie) → 5 días.
        self.assertEqual(vac.dias_por_antiguedad(date(2026, 8, 3), 2026), 5)
        self.assertEqual(vac.dias_por_antiguedad(date(2026, 6, 30), 2026), 14)

    def test_ingreso_posterior_al_anio(self):
        self.assertEqual(vac.dias_por_antiguedad(date(2027, 1, 2), 2026), 0)

    def test_semanas(self):
        self.assertEqual(vac.semanas_y_dias(14), "2 semanas")
        self.assertEqual(vac.semanas_y_dias(21), "3 semanas")
        self.assertEqual(vac.semanas_y_dias(10), "1 semana y 3 días")
        self.assertEqual(vac.semanas_y_dias(1), "1 día")
        self.assertEqual(vac.semanas_y_dias(0), "0 días")

    def test_anio_vigente_desde_octubre(self):
        self.assertEqual(vac.anio_vigente(date(2026, 9, 30)), 2025)
        self.assertEqual(vac.anio_vigente(date(2026, 10, 1)), 2026)

    def test_antiguedad(self):
        self.assertEqual(vac.antiguedad_anios(date(2020, 5, 10), date(2026, 5, 9)), 5)
        self.assertEqual(vac.antiguedad_anios(date(2020, 5, 10), date(2026, 5, 10)), 6)


@override_settings(MEDIA_ROOT=MEDIA_PRUEBA)
class VacacionesServicioTests(TestCase):
    """Cadena de períodos desde el año de ingreso."""

    def setUp(self):
        self.gerente = crear_usuario(rol=ROL_GERENCIA)
        self.empleado = crear_usuario(rol=ROL_TECNICOS)
        self.ingreso = date(2015, 3, 1)
        perfil = servicios.perfil_de(self.empleado)
        perfil.fecha_ingreso = self.ingreso
        perfil.save()
        self.vigente = vac.anio_vigente()

    def periodo(self, anio):
        return PeriodoVacaciones.objects.get(usuario=self.empleado, anio=anio)

    def test_imputacion_por_fecha(self):
        self.assertEqual(vac.anio_de_fecha(date(2026, 9, 30)), 2025)
        self.assertEqual(vac.anio_de_fecha(date(2026, 10, 1)), 2026)
        self.assertEqual(vac.anio_de_fecha(date(2027, 1, 15)), 2026)
        self.assertEqual(vac.fecha_fin_periodo(2026), date(2027, 9, 30))

    def test_sin_fecha_de_alta(self):
        otro = crear_usuario()
        with self.assertRaisesMessage(ValidationError, "fecha de alta"):
            vac.abrir_periodo(otro, self.vigente, self.gerente)

    def test_no_se_abre_antes_de_octubre(self):
        with self.assertRaisesMessage(ValidationError, "a partir del"):
            vac.abrir_periodo(self.empleado, self.vigente + 1, self.gerente)

    def test_genera_todos_los_periodos_desde_el_ingreso(self):
        self.assertEqual(vac.faltantes(self.empleado), list(range(2015, self.vigente + 1)))

        vac.abrir_periodo(self.empleado, self.vigente, self.gerente)

        anios = list(PeriodoVacaciones.objects.filter(usuario=self.empleado)
                     .order_by("anio").values_list("anio", flat=True))
        self.assertEqual(anios, list(range(2015, self.vigente + 1)))
        self.assertEqual(vac.faltantes(self.empleado), [])

        self.assertEqual(self.periodo(2015).dias_corresponden, 14)
        self.assertEqual(self.periodo(2019).dias_corresponden, 14)   # 4 años y 10 meses al 31/12
        self.assertEqual(self.periodo(2020).dias_corresponden, 21)   # más de 5 al 31/12/2020
        self.assertEqual(self.periodo(2025).dias_corresponden, 28)   # más de 10
        self.assertEqual(self.periodo(2015).fecha_inicio, date(2015, 10, 1))

        # Sin vacaciones tomadas, todo se arrastra.
        self.assertEqual(self.periodo(2016).dias_no_gozados, 14)
        self.assertTrue(self.periodo(2015).cerrado)
        self.assertFalse(self.periodo(self.vigente).cerrado)
        total = sum(vac.dias_por_antiguedad(self.ingreso, a) for a in range(2015, self.vigente + 1))
        self.assertEqual(vac.resumen(self.empleado).restantes, total)

        with self.assertRaisesMessage(ValidationError, "ya está abierto"):
            vac.abrir_periodo(self.empleado, self.vigente, self.gerente)

    def test_completa_huecos_sin_duplicar(self):
        vac.abrir_periodo(self.empleado, 2018, self.gerente)
        creados = vac.generar_periodos(self.empleado, 2020, self.gerente)
        self.assertEqual([p.anio for p in creados], [2019, 2020])
        self.assertEqual(vac.generar_periodos(self.empleado, 2020, self.gerente), [])

    def test_carga_historica_recalcula_el_arrastre(self):
        vac.generar_periodos(self.empleado, 2017, self.gerente)
        # Vacaciones de enero de 2016: pertenecen al período 2015.
        s = vac.solicitar(self.empleado, date(2016, 1, 4), date(2016, 1, 13), "", self.gerente, asignar=True)
        self.assertEqual(s.periodo.anio, 2015)
        self.assertEqual(s.dias, 10)

        self.assertEqual(self.periodo(2015).dias_restantes(), 4)
        self.assertEqual(self.periodo(2016).dias_no_gozados, 4)
        self.assertEqual(self.periodo(2017).dias_no_gozados, 4 + 14)

        # Cancelarla devuelve los días a toda la cadena.
        vac.cancelar(s, self.gerente, gestiona=True)
        self.assertEqual(self.periodo(2017).dias_no_gozados, 28)

    def test_no_se_puede_dejar_un_periodo_en_negativo(self):
        vac.generar_periodos(self.empleado, 2016, self.gerente)
        vac.solicitar(self.empleado, date(2016, 10, 3), date(2016, 10, 30), "", self.gerente, asignar=True)  # 28 días en 2016
        # Tomar días en 2015 deja a 2016 sin el arrastre que ya usó.
        with self.assertRaisesMessage(ValidationError, "No alcanzan los días"):
            vac.solicitar(self.empleado, date(2015, 11, 2), date(2015, 11, 4), "", self.gerente, asignar=True)
        self.assertEqual(SolicitudVacaciones.objects.count(), 1)

    def test_fechas_anteriores_al_ingreso_o_sin_periodo(self):
        vac.generar_periodos(self.empleado, 2016, self.gerente)
        with self.assertRaisesMessage(ValidationError, "anteriores a su ingreso"):
            vac.solicitar(self.empleado, date(2014, 12, 1), date(2014, 12, 2), "", self.gerente, asignar=True)
        with self.assertRaisesMessage(ValidationError, "todavía no está abierto"):
            vac.solicitar(self.empleado, date(2017, 10, 2), date(2017, 10, 3), "", self.gerente, asignar=True)

    def test_pedido_del_empleado(self):
        vac.abrir_periodo(self.empleado, self.vigente, self.gerente)
        desde = timezone.localdate() + timedelta(days=1)
        if vac.anio_de_fecha(desde) != self.vigente:   # 30 de septiembre
            desde += timedelta(days=1)

        s = vac.solicitar(self.empleado, desde, desde + timedelta(days=6), "Viaje", self.empleado)
        self.assertEqual((s.dias, s.estado), (7, SolicitudVacaciones.Estado.PENDIENTE))

        r = vac.resumen(self.empleado)
        self.assertEqual(r.pedidos, 7)
        self.assertEqual(r.restantes, r.totales)
        self.assertEqual(r.disponibles, r.totales - 7)

        with self.assertRaisesMessage(ValidationError, "en esas fechas"):
            vac.solicitar(self.empleado, desde + timedelta(days=3), desde + timedelta(days=8), "", self.empleado)

        vac.aprobar(s, self.gerente)
        r = vac.resumen(self.empleado)
        self.assertEqual((r.tomados, r.pedidos, r.restantes), (7, 0, r.totales - 7))

    def test_empleado_no_pide_con_fecha_pasada(self):
        vac.abrir_periodo(self.empleado, self.vigente, self.gerente)
        ayer = timezone.localdate() - timedelta(days=1)
        with self.assertRaisesMessage(ValidationError, "fecha pasada"):
            vac.solicitar(self.empleado, ayer, ayer, "", self.empleado)

    def test_rechazo_exige_motivo(self):
        vac.abrir_periodo(self.empleado, self.vigente, self.gerente)
        desde = timezone.localdate() + timedelta(days=2)
        s = vac.solicitar(self.empleado, desde, desde, "", self.empleado)
        with self.assertRaisesMessage(ValidationError, "motivo"):
            vac.rechazar(s, self.gerente, " ")
        vac.rechazar(s, self.gerente, "Hay obra esa semana")
        s.refresh_from_db()
        self.assertEqual(s.estado, SolicitudVacaciones.Estado.RECHAZADA)

        asignada = vac.solicitar(self.empleado, desde, desde, "", self.gerente, asignar=True)
        with self.assertRaisesMessage(ValidationError, "ya no se puede cancelar"):
            vac.cancelar(asignada, self.empleado)

    def test_ajuste_manual(self):
        vac.generar_periodos(self.empleado, 2016, self.gerente)
        vac.ajustar_periodo(self.periodo(2015), -4, "Acuerdo")
        self.assertEqual(self.periodo(2015).dias_totales, 10)
        self.assertEqual(self.periodo(2016).dias_no_gozados, 10)

        vac.solicitar(self.empleado, date(2015, 10, 5), date(2015, 10, 14), "", self.gerente, asignar=True)
        with self.assertRaisesMessage(ValidationError, "No alcanzan"):
            vac.ajustar_periodo(self.periodo(2015), -5, "")
        self.assertEqual(self.periodo(2015).dias_ajuste, -4)

    def test_cambio_de_fecha_de_alta_recalcula(self):
        vac.generar_periodos(self.empleado, 2016, self.gerente)
        perfil = Perfil.objects.get(usuario=self.empleado)
        perfil.fecha_ingreso = date(2015, 9, 1)   # segundo semestre
        perfil.save()
        vac.recalcular(self.empleado)
        self.assertEqual(self.periodo(2015).dias_corresponden, vac.dias_por_antiguedad(date(2015, 9, 1), 2015))
        self.assertLess(self.periodo(2015).dias_corresponden, 14)


# ======================================================
# PERSONAL: VISTAS
# ======================================================

@override_settings(MEDIA_ROOT=MEDIA_PRUEBA)
class PersonalVistasTests(TestCase):
    def setUp(self):
        self.gerente = crear_usuario(rol=ROL_GERENCIA)
        self.empleado = crear_usuario(rol=ROL_TECNICOS, first_name="Luis", last_name="Pérez")

    def url(self, nombre, *args):
        return reverse(nombre, args=args)

    def test_empleado_no_entra_a_personal(self):
        self.client.force_login(self.empleado)
        for url in (self.url("personal:lista"), self.url("personal:datos", self.gerente.pk),
                    self.url("personal:vacaciones", self.gerente.pk)):
            with self.subTest(url):
                self.assertEqual(self.client.get(url, HTTP_HOST="localhost").status_code, 403)
        r = self.client.post(self.url("personal:abrir_periodo_todos"), {"anio": vac.anio_vigente()},
                             HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(PeriodoVacaciones.objects.exists())

    def test_gerencia_carga_datos_laborales(self):
        self.client.force_login(self.gerente)
        r = self.client.get(self.url("personal:lista"), HTTP_HOST="localhost")
        self.assertContains(r, "Luis Pérez")

        # Dígito verificador de 20-12345678-?, calculado para no usar un número real.
        pesos = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
        resto = sum(int(n) * p for n, p in zip("2012345678", pesos)) % 11
        digito = {0: 0, 1: 9}.get(resto, 11 - resto)

        datos = {"domicilio": "Mitre 100", "localidad": "Resistencia", "provincia": "Chaco",
                 "dni": "12.345.678", "cuil": f"2012345678{(digito + 1) % 10}",
                 "fecha_nacimiento": "1990-01-15", "fecha_ingreso": "2019-04-01",
                 "estado": "activo", "fecha_baja": ""}
        r = self.client.post(self.url("personal:datos", self.empleado.pk), datos, HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "dígito verificador")

        datos["cuil"] = f"2012345678{digito}"
        r = self.client.post(self.url("personal:datos", self.empleado.pk), datos, HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 302)
        perfil = Perfil.objects.get(usuario=self.empleado)
        self.assertEqual(perfil.dni, "12345678")
        self.assertEqual(perfil.cuil, f"20-12345678-{digito}")
        self.assertEqual(perfil.fecha_ingreso, date(2019, 4, 1))

    def test_baja_exige_fecha(self):
        self.client.force_login(self.gerente)
        r = self.client.post(self.url("personal:datos", self.empleado.pk),
                             {"estado": "baja", "fecha_baja": ""}, HTTP_HOST="localhost")
        self.assertContains(r, "Indicá la fecha de baja")

    def test_documentos(self):
        self.client.force_login(self.gerente)
        archivo = SimpleUploadedFile("dni frente.pdf", b"%PDF-1.4 prueba", content_type="application/pdf")
        self.client.post(self.url("personal:documento_subir", self.empleado.pk),
                         {"tipo": "dni", "descripcion": "Frente", "archivo": archivo}, HTTP_HOST="localhost")
        documento = DocumentoPersonal.objects.get(usuario=self.empleado)
        self.assertEqual(documento.nombre_original, "dni frente.pdf")
        self.assertEqual(documento.cargado_por, self.gerente)

        malo = SimpleUploadedFile("script.exe", b"MZ", content_type="application/octet-stream")
        self.client.post(self.url("personal:documento_subir", self.empleado.pk),
                         {"tipo": "otro", "archivo": malo}, HTTP_HOST="localhost")
        self.assertEqual(DocumentoPersonal.objects.count(), 1)

        # El empleado descarga el suyo; otro empleado no.
        self.client.force_login(self.empleado)
        r = self.client.get(self.url("perfil:documento", documento.pk), HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])
        r.close()
        self.assertContains(self.client.get(self.url("perfil:datos"), HTTP_HOST="localhost"), "Frente")

        otro = crear_usuario(rol=ROL_TECNICOS)
        self.client.force_login(otro)
        self.assertEqual(self.client.get(self.url("perfil:documento", documento.pk),
                                         HTTP_HOST="localhost").status_code, 404)

        self.client.force_login(self.gerente)
        self.client.post(self.url("personal:documento_retirar", self.empleado.pk, documento.pk),
                         HTTP_HOST="localhost")
        documento.refresh_from_db()
        self.assertFalse(documento.is_active)
        self.assertEqual(documento.retirado_por, self.gerente)

    def test_circuito_de_vacaciones(self):
        perfil = servicios.perfil_de(self.empleado)
        perfil.fecha_ingreso = date(2018, 2, 1)
        perfil.save()
        anio = vac.anio_vigente()

        self.client.force_login(self.gerente)
        self.client.post(self.url("personal:abrir_periodo_todos"), {"anio": anio}, HTTP_HOST="localhost")
        periodo = PeriodoVacaciones.objects.get(usuario=self.empleado, anio=anio)
        self.assertEqual(PeriodoVacaciones.objects.filter(usuario=self.empleado).count(), anio - 2018 + 1)
        self.assertFalse(PeriodoVacaciones.objects.filter(usuario=self.gerente).exists())  # sin fecha de alta

        # El empleado pide.
        self.client.force_login(self.empleado)
        desde = timezone.localdate() + timedelta(days=2)
        if vac.anio_de_fecha(desde) != anio:
            desde = date(anio + 1, 10, 1) - timedelta(days=20)
        r = self.client.post(self.url("perfil:vacaciones"), {
            "fecha_desde": desde.isoformat(), "fecha_hasta": (desde + timedelta(days=13)).isoformat(),
            "comentario": "Vacaciones de verano",
        }, HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 302)
        solicitud = SolicitudVacaciones.objects.get(usuario=self.empleado)
        self.assertEqual((solicitud.dias, solicitud.estado), (14, "pendiente"))

        # El empleado no puede aprobarse.
        self.client.post(self.url("perfil:solicitud_accion", solicitud.pk, "aprobar"), HTTP_HOST="localhost")
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "pendiente")

        # Gerencia la ve pendiente y la asigna desde la lista.
        self.client.force_login(self.gerente)
        self.assertContains(self.client.get(self.url("personal:lista"), HTTP_HOST="localhost"),
                            "Vacaciones pendientes")
        r = self.client.post(self.url("personal:solicitud_accion", self.empleado.pk, solicitud.pk, "aprobar"),
                             {"siguiente": "lista"}, HTTP_HOST="localhost")
        self.assertRedirects(r, self.url("personal:lista"), fetch_redirect_response=False)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "aprobada")
        self.assertEqual(solicitud.respondida_por, self.gerente)

        self.client.force_login(self.empleado)
        r = self.client.get(self.url("perfil:vacaciones"), HTTP_HOST="localhost")
        self.assertContains(r, "Asignada")
        periodo.refresh_from_db()
        self.assertContains(r, f"{periodo.dias_totales - 14} <small>días</small>", html=False)

    def test_gerencia_asigna_directo(self):
        perfil = servicios.perfil_de(self.empleado)
        perfil.fecha_ingreso = date(2018, 2, 1)
        perfil.save()
        self.client.force_login(self.gerente)
        r = self.client.get(self.url("personal:vacaciones", self.empleado.pk), HTTP_HOST="localhost")
        self.assertContains(r, f"Generar períodos 2018–{vac.anio_vigente()}")
        self.client.post(self.url("personal:abrir_periodo", self.empleado.pk), {"anio": vac.anio_vigente()},
                         HTTP_HOST="localhost")
        self.assertEqual(vac.faltantes(self.empleado), [])

        # Carga histórica: vacaciones de enero de 2019 (período 2018).
        self.client.post(self.url("personal:vacaciones", self.empleado.pk), {
            "fecha_desde": "2019-01-07", "fecha_hasta": "2019-01-20",
        }, HTTP_HOST="localhost")
        solicitud = SolicitudVacaciones.objects.get(usuario=self.empleado)
        self.assertEqual((solicitud.estado, solicitud.periodo.anio), ("aprobada", 2018))

        r = self.client.get(self.url("personal:vacaciones", self.empleado.pk), HTTP_HOST="localhost")
        self.assertContains(r, "Historia de vacaciones desde 2018")

        periodo = PeriodoVacaciones.objects.get(usuario=self.empleado, anio=2018)
        self.client.post(self.url("personal:periodo_editar", self.empleado.pk, periodo.pk),
                         {"dias_ajuste": "2", "observaciones": "Compensación"}, HTTP_HOST="localhost")
        periodo.refresh_from_db()
        self.assertEqual((periodo.dias_ajuste, periodo.observaciones), (2, "Compensación"))


# ======================================================
# ACTIVIDAD
# ======================================================

class ActividadTests(TestCase):
    def setUp(self):
        self.gerente = crear_usuario(rol=ROL_GERENCIA)
        self.empleado = crear_usuario(rol=ROL_TECNICOS)

    def test_registra_el_ingreso(self):
        self.client.post(reverse("login"), {"username": self.empleado.email, "password": CLAVE},
                         HTTP_HOST="localhost", HTTP_USER_AGENT="Navegador de prueba")
        ingreso = RegistroIngreso.objects.get(usuario=self.empleado)
        self.assertEqual(ingreso.navegador, "Navegador de prueba")

        r = self.client.get(reverse("perfil:actividad"), HTTP_HOST="localhost")
        self.assertContains(r, "Ingresó al sistema")

    def test_junta_la_actividad_de_los_modulos(self):
        from apps.perfil.actividad import actividad

        proyecto = crear_proyecto(creado_por=self.empleado)
        ot = crear_orden_trabajo()
        ot.usuario_inicio = self.empleado
        ot.fecha_inicio = timezone.now()
        type(ot).objects.filter(pk=ot.pk).update(usuario_inicio=self.empleado, fecha_inicio=ot.fecha_inicio)

        eventos = actividad(self.empleado)
        textos = [e.texto for e in eventos]
        self.assertTrue(any(f"Creó el proyecto {proyecto.codigo}" in t for t in textos))
        self.assertTrue(any(f"Inició la OT {ot.codigo}" in t for t in textos))
        self.assertEqual([e for e in actividad(self.empleado, "ot")][0].categoria, "ot")
        self.assertEqual(eventos, sorted(eventos, key=lambda e: e.fecha, reverse=True))

    def test_gerencia_ve_la_actividad_de_otro_pero_el_empleado_no(self):
        RegistroIngreso.objects.create(usuario=self.empleado)
        self.client.force_login(self.gerente)
        r = self.client.get(reverse("personal:actividad", args=[self.empleado.pk]), HTTP_HOST="localhost")
        self.assertContains(r, "Ingresó al sistema")

        otro = crear_usuario(rol=ROL_TECNICOS)
        self.client.force_login(otro)
        r = self.client.get(reverse("personal:actividad", args=[self.empleado.pk]), HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 403)


# ======================================================
# ADMIN: AJUSTE DE VALORES
# ======================================================

class AdminVacacionesTests(TestCase):
    def setUp(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory

        self.admin_user = crear_usuario(superusuario=True)
        self.empleado = crear_usuario(rol=ROL_TECNICOS)
        perfil = servicios.perfil_de(self.empleado)
        perfil.fecha_ingreso = date(2015, 3, 1)
        perfil.save()
        vac.generar_periodos(self.empleado, 2017, self.admin_user)

        self.periodo_admin = site._registry[PeriodoVacaciones]
        self.solicitud_admin = site._registry[SolicitudVacaciones]
        self.request = RequestFactory().post("/")
        self.request.user = self.admin_user
        self.request._messages = type("M", (), {"add": lambda *a, **k: None})()

    def periodo(self, anio):
        return PeriodoVacaciones.objects.get(usuario=self.empleado, anio=anio)

    def guardar_periodo(self, periodo, **datos):
        from apps.perfil.admin import PeriodoVacacionesForm

        valores = {
            "dias_corresponden_manual": "", "dias_no_gozados_manual": "", "dias_ajuste": "0",
            "observaciones": "",
        }
        valores.update({k: "" if v is None else str(v) for k, v in datos.items()})
        form_class = self.periodo_admin.get_form(self.request, periodo)
        form = form_class(valores, instance=periodo)
        if form.is_valid():
            self.periodo_admin.save_model(self.request, form.save(commit=False), form, True)
        return form

    def test_valores_manuales_reemplazan_el_calculo_y_se_propagan(self):
        form = self.guardar_periodo(self.periodo(2015), dias_corresponden_manual=20)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(self.periodo(2015).dias_corresponden, 20)
        self.assertEqual(self.periodo(2016).dias_no_gozados, 20)
        self.assertEqual(self.periodo(2017).dias_no_gozados, 34)

        self.guardar_periodo(self.periodo(2016), dias_no_gozados_manual=0)
        self.assertEqual(self.periodo(2016).dias_no_gozados, 0)
        self.assertEqual(self.periodo(2017).dias_no_gozados, 14)

        # Vacío: vuelve al cálculo automático.
        self.guardar_periodo(self.periodo(2015))
        self.guardar_periodo(self.periodo(2016))
        self.assertEqual(self.periodo(2015).dias_corresponden, 14)
        self.assertEqual(self.periodo(2017).dias_no_gozados, 28)

    def test_rechaza_un_ajuste_que_deja_saldo_negativo(self):
        vac.solicitar(self.empleado, date(2015, 10, 5), date(2015, 10, 14), "", self.admin_user, asignar=True)
        form = self.guardar_periodo(self.periodo(2015), dias_corresponden_manual=5)
        self.assertFalse(form.is_valid())
        self.assertIn("No alcanzan", str(form.non_field_errors()))
        self.assertIsNone(self.periodo(2015).dias_corresponden_manual)
        self.assertEqual(self.periodo(2015).dias_corresponden, 14)

    def test_alta_de_periodo_valida_el_anio(self):
        from apps.perfil.admin import PeriodoVacacionesForm

        form_class = self.periodo_admin.get_form(self.request, None)
        form = form_class({"usuario": self.empleado.pk, "anio": "2014", "dias_ajuste": "0"})
        self.assertFalse(form.is_valid())
        self.assertIn("anio", form.errors)

        form = form_class({"usuario": self.empleado.pk, "anio": "2018", "dias_ajuste": "0"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.instance.pk)
        self.periodo_admin.save_model(self.request, form.save(commit=False), form, False)
        self.assertEqual(self.periodo(2018).dias_corresponden, 14)
        self.assertEqual(self.periodo(2018).dias_no_gozados, 42)
        self.assertTrue(self.periodo(2017).cerrado)

    def test_solicitud_desde_el_admin(self):
        form_class = self.solicitud_admin.get_form(self.request, None)
        datos = {"usuario": self.empleado.pk, "fecha_desde": "2016-01-04", "fecha_hasta": "2016-01-13",
                 "estado": "aprobada", "comentario": "", "respuesta": ""}
        form = form_class(datos)
        self.assertTrue(form.is_valid(), form.errors)
        self.solicitud_admin.save_model(self.request, form.save(commit=False), form, False)

        solicitud = SolicitudVacaciones.objects.get()
        self.assertEqual((solicitud.periodo.anio, solicitud.dias), (2015, 10))
        self.assertEqual(solicitud.solicitada_por, self.admin_user)
        self.assertEqual(solicitud.respondida_por, self.admin_user)
        self.assertEqual(self.periodo(2016).dias_no_gozados, 4)

        # Superpuesta o en un período que no existe.
        self.assertFalse(form_class(dict(datos, fecha_desde="2016-01-10", fecha_hasta="2016-01-11")).is_valid())
        self.assertIn("fecha_desde", form_class(dict(datos, fecha_desde="2019-01-07", fecha_hasta="2019-01-08")).errors)

        # Cambiar las fechas recalcula; borrarla devuelve los días.
        form = self.solicitud_admin.get_form(self.request, solicitud)(
            dict(datos, fecha_hasta="2016-01-06"), instance=solicitud,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.solicitud_admin.save_model(self.request, form.save(commit=False), form, True)
        self.assertEqual(self.periodo(2016).dias_no_gozados, 11)

        self.solicitud_admin.delete_model(self.request, SolicitudVacaciones.objects.get())
        self.assertEqual(self.periodo(2016).dias_no_gozados, 14)

    def test_paginas_del_admin(self):
        self.client.force_login(self.admin_user)
        for nombre, args in (
            ("admin:perfil_periodovacaciones_changelist", []),
            ("admin:perfil_periodovacaciones_change", [self.periodo(2015).pk]),
            ("admin:perfil_periodovacaciones_add", []),
            ("admin:perfil_solicitudvacaciones_add", []),
            ("admin:perfil_perfil_changelist", []),
        ):
            with self.subTest(nombre):
                r = self.client.get(reverse(nombre, args=args), HTTP_HOST="localhost")
                self.assertEqual(r.status_code, 200)

    def test_gerencia_tiene_acceso_en_el_admin(self):
        from apps.common.testing import crear_roles

        crear_roles()
        gerente = crear_usuario(rol=ROL_GERENCIA)
        self.assertTrue(gerente.has_perm("perfil.change_periodovacaciones"))
        self.assertTrue(gerente.has_perm("perfil.add_solicitudvacaciones"))
        self.assertFalse(gerente.has_perm("perfil.delete_perfil"))
