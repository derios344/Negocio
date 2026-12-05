"""Pruebas de seguridad: autenticación, permisos, CSRF, validación y
configuración de producción."""
import json
import os
import subprocess
import sys
import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.admin.sites import site as admin_site
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse

from .models import Cliente, Movimiento, Producto, Venta
from .permisos import GRUPO_ENCARGADOS, PERMISOS_ENCARGADO, asegurar_grupo_encargados

BASE_DIR = Path(settings.BASE_DIR)


class AutenticacionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.usuario = get_user_model().objects.create_user(
            username="cajero", password="prueba-segura-123"
        )

    def tearDown(self):
        cache.clear()

    def test_todas_las_pantallas_requieren_sesion(self):
        rutas = [
            reverse(n) for n in (
                "dashboard", "graficas", "reposicion", "movimientos", "nuevo_movimiento",
                "cierre_caja", "productos", "nuevo_producto", "ajustar_stock", "clientes",
                "nuevo_cliente", "ventas", "nueva_venta", "fiados",
            )
        ] + [reverse("editar_producto", args=[1])]
        for ruta in rutas:
            with self.subTest(ruta=ruta):
                respuesta = self.client.get(ruta)
                self.assertEqual(respuesta.status_code, 302)
                self.assertTrue(respuesta["Location"].startswith(reverse("login")))

    def test_acciones_post_requieren_sesion(self):
        venta = Venta.objects.create(
            creado_por=self.usuario, metodo=Venta.Metodo.EFECTIVO, total=Decimal("10.00"),
        )
        for ruta in (
            reverse("anular_venta", args=[venta.pk]),
            reverse("retiro_mensual"),
            reverse("pagar_fiado", args=[venta.pk]),
        ):
            with self.subTest(ruta=ruta):
                respuesta = self.client.post(ruta, {"motivo": "x"})
                self.assertEqual(respuesta.status_code, 302)
                self.assertIn(reverse("login"), respuesta["Location"])
        venta.refresh_from_db()
        self.assertFalse(venta.anulada)

    def test_login_correcto_respeta_next_interno(self):
        respuesta = self.client.post(
            reverse("login") + "?next=/ventas/",
            {"username": "cajero", "password": "prueba-segura-123"},
        )
        self.assertRedirects(respuesta, "/ventas/", fetch_redirect_response=False)

    def test_login_ignora_next_externo(self):
        for destino in ("https://evil.example/", "//evil.example/", "javascript:alert(1)"):
            with self.subTest(destino=destino):
                self.client.logout()
                respuesta = self.client.post(
                    reverse("login"),
                    {"username": "cajero", "password": "prueba-segura-123", "next": destino},
                )
                self.assertRedirects(respuesta, reverse("dashboard"), fetch_redirect_response=False)

    def test_login_no_se_cachea(self):
        respuesta = self.client.get(reverse("login"))
        self.assertIn("no-store", respuesta["Cache-Control"])

    @override_settings(LOGIN_MAX_INTENTOS=3)
    def test_bloquea_tras_intentos_fallidos_incluso_con_clave_correcta(self):
        for _ in range(3):
            respuesta = self.client.post(reverse("login"), {"username": "cajero", "password": "mala"})
            self.assertEqual(respuesta.status_code, 200)
            self.assertContains(respuesta, "Usuario o contraseña incorrectos")
        respuesta = self.client.post(
            reverse("login"), {"username": "cajero", "password": "prueba-segura-123"},
        )
        self.assertEqual(respuesta.status_code, 429)
        self.assertNotIn("_auth_user_id", self.client.session)

    @override_settings(LOGIN_MAX_INTENTOS=3)
    def test_login_exitoso_reinicia_contador(self):
        for _ in range(2):
            self.client.post(reverse("login"), {"username": "cajero", "password": "mala"})
        self.client.post(reverse("login"), {"username": "cajero", "password": "prueba-segura-123"})
        self.client.logout()
        for _ in range(2):
            self.client.post(reverse("login"), {"username": "cajero", "password": "mala"})
        respuesta = self.client.post(
            reverse("login"), {"username": "cajero", "password": "prueba-segura-123"},
        )
        self.assertEqual(respuesta.status_code, 302)

    def test_usuario_inactivo_no_ingresa(self):
        self.usuario.is_active = False
        self.usuario.save()
        respuesta = self.client.post(
            reverse("login"), {"username": "cajero", "password": "prueba-segura-123"},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_solo_por_post(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.client.post(reverse("logout"))
        self.assertNotIn("_auth_user_id", self.client.session)


class CsrfTests(TestCase):
    def setUp(self):
        cache.clear()
        self.usuario = get_user_model().objects.create_user(
            username="cajero", password="prueba-segura-123"
        )
        self.client = Client(enforce_csrf_checks=True)

    def test_login_sin_token_csrf_es_rechazado(self):
        respuesta = self.client.post(
            reverse("login"), {"username": "cajero", "password": "prueba-segura-123"},
        )
        self.assertEqual(respuesta.status_code, 403)

    def test_post_autenticado_sin_token_csrf_es_rechazado(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.post(
            reverse("nuevo_movimiento"),
            {"tipo": "SALIDA", "importe": "100", "metodo": "EFECTIVO"},
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Movimiento.objects.exists())

    def test_post_con_token_csrf_funciona(self):
        self.client.force_login(self.usuario)
        self.client.get(reverse("nuevo_movimiento"))
        token = self.client.cookies[settings.CSRF_COOKIE_NAME].value
        respuesta = self.client.post(
            reverse("nuevo_movimiento"),
            {"tipo": "SALIDA", "importe": "100", "metodo": "EFECTIVO", "csrfmiddlewaretoken": token},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Movimiento.objects.count(), 1)

    def test_formularios_incluyen_token(self):
        self.client.force_login(self.usuario)
        for ruta in ("nueva_venta", "nuevo_movimiento", "cierre_caja", "reposicion", "nuevo_cliente"):
            with self.subTest(ruta=ruta):
                self.assertContains(self.client.get(reverse(ruta)), "csrfmiddlewaretoken")


class PermisosTests(TestCase):
    def setUp(self):
        cache.clear()
        user_model = get_user_model()
        self.cajero = user_model.objects.create_user(username="cajero", password="prueba-segura-123")
        self.encargado = user_model.objects.create_user(username="encargado", password="prueba-segura-123")
        self.encargado.groups.add(asegurar_grupo_encargados())
        self.producto = Producto.objects.create(nombre="Pan", precio=Decimal("100.00"), stock=Decimal("10"))

    def _venta(self):
        venta = Venta.objects.create(
            creado_por=self.cajero, metodo=Venta.Metodo.EFECTIVO, total=Decimal("100.00"),
        )
        venta.items.create(
            producto=self.producto, nombre_producto="Pan",
            cantidad=Decimal("1"), precio_unitario=Decimal("100.00"),
        )
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.ENTRADA, importe=Decimal("100.00"),
            metodo=Movimiento.Metodo.EFECTIVO, creado_por=self.cajero, venta=venta,
        )
        return venta

    def test_grupo_encargados_tiene_los_permisos_sensibles(self):
        for permiso in PERMISOS_ENCARGADO:
            with self.subTest(permiso=permiso):
                self.assertTrue(self.encargado.has_perm(permiso))
                self.assertFalse(self.cajero.has_perm(permiso))

    def test_cajero_sigue_pudiendo_vender_y_registrar(self):
        self.client.force_login(self.cajero)
        respuesta = self.client.post(reverse("nueva_venta"), {
            "cliente": "", "metodo": "EFECTIVO", "saldo_fiado": "", "metodo_abono": "EFECTIVO",
            "items-TOTAL_FORMS": "1", "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "0", "items-MAX_NUM_FORMS": "1000",
            "items-0-producto": str(self.producto.pk), "items-0-cantidad": "1",
        })
        self.assertRedirects(respuesta, reverse("ventas"))
        respuesta = self.client.post(
            reverse("nuevo_movimiento"), {"tipo": "SALIDA", "importe": "50", "metodo": "EFECTIVO"},
        )
        self.assertRedirects(respuesta, reverse("dashboard"))

    def test_cajero_no_puede_anular_venta(self):
        venta = self._venta()
        self.client.force_login(self.cajero)
        respuesta = self.client.post(reverse("anular_venta", args=[venta.pk]), {"motivo": "fraude"})
        self.assertRedirects(respuesta, reverse("ventas"))
        venta.refresh_from_db()
        self.producto.refresh_from_db()
        self.assertFalse(venta.anulada)
        self.assertEqual(self.producto.stock, Decimal("10"))
        self.assertFalse(Movimiento.objects.filter(anulado=True).exists())

    def test_encargado_puede_anular_venta(self):
        venta = self._venta()
        self.client.force_login(self.encargado)
        self.client.post(reverse("anular_venta", args=[venta.pk]), {"motivo": "error de carga"})
        venta.refresh_from_db()
        self.assertTrue(venta.anulada)

    def test_cajero_no_puede_anular_movimiento(self):
        mov = Movimiento.objects.create(
            tipo=Movimiento.Tipo.SALIDA, importe=Decimal("10"),
            metodo=Movimiento.Metodo.EFECTIVO, creado_por=self.cajero,
        )
        self.client.force_login(self.cajero)
        self.client.post(reverse("anular_movimiento", args=[mov.pk]), {"motivo": "x"})
        mov.refresh_from_db()
        self.assertFalse(mov.anulado)

    def test_cajero_no_puede_confirmar_retiro_mensual(self):
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.ENTRADA, importe=Decimal("1000"),
            metodo=Movimiento.Metodo.EFECTIVO, creado_por=self.cajero,
        )
        self.client.force_login(self.cajero)
        self.client.post(reverse("retiro_mensual"), {"metodo": "EFECTIVO"})
        self.assertFalse(Movimiento.objects.filter(tipo=Movimiento.Tipo.SALIDA).exists())

    def test_cajero_no_puede_editar_producto_ni_ajustar_stock(self):
        self.client.force_login(self.cajero)
        respuesta = self.client.post(
            reverse("editar_producto", args=[self.producto.pk]),
            {"nombre": "Pan", "codigo": "", "precio": "1", "stock_minimo": "0", "activo": "on"},
        )
        self.assertRedirects(respuesta, reverse("productos"))
        respuesta = self.client.post(
            reverse("ajustar_stock"),
            {"producto": self.producto.pk, "operacion": "QUITAR", "cantidad": "5", "motivo": "x"},
        )
        self.assertRedirects(respuesta, reverse("productos"))
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.precio, Decimal("100.00"))
        self.assertEqual(self.producto.stock, Decimal("10"))

    def test_botones_sensibles_ocultos_para_cajero(self):
        self._venta()
        self.client.force_login(self.cajero)
        self.assertNotContains(self.client.get(reverse("ventas")), "Anular venta")
        productos = self.client.get(reverse("productos"))
        self.assertNotContains(productos, reverse("ajustar_stock"))
        self.assertNotContains(productos, reverse("editar_producto", args=[self.producto.pk]))
        self.client.force_login(self.encargado)
        self.assertContains(self.client.get(reverse("ventas")), "Anular venta")

    def test_comando_asignar_encargado(self):
        call_command("asignar_encargado", "cajero", stdout=StringIO())
        self.cajero = get_user_model().objects.get(pk=self.cajero.pk)
        self.assertTrue(self.cajero.groups.filter(name=GRUPO_ENCARGADOS).exists())
        call_command("asignar_encargado", "cajero", "--quitar", stdout=StringIO())
        self.assertFalse(self.cajero.groups.filter(name=GRUPO_ENCARGADOS).exists())

    def test_admin_no_permite_editar_ni_borrar_registros_contables(self):
        request = RequestFactory().get("/")
        request.user = get_user_model().objects.create_superuser("jefe", "", "prueba-segura-123")
        for modelo in (Movimiento, Venta):
            model_admin = admin_site._registry[modelo]
            with self.subTest(modelo=modelo.__name__):
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request))
                self.assertFalse(model_admin.has_delete_permission(request))
        self.assertIn("stock", admin_site._registry[Producto].get_readonly_fields(request))


class ValidacionTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="cajero", password="prueba-segura-123")
        self.client.force_login(self.usuario)

    def test_cierre_rechaza_valores_no_numericos_o_especiales(self):
        for valor in ("NaN", "Infinity", "-1", "abc", "1e400", "99999999999999"):
            with self.subTest(valor=valor):
                respuesta = self.client.post(reverse("cierre_caja"), {"efectivo_real": valor})
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(respuesta.context["error"], "Ingresá un importe válido, igual o mayor que cero.")
                self.assertIsNone(respuesta.context["diferencia"])

    def test_cierre_acepta_coma_decimal(self):
        respuesta = self.client.post(reverse("cierre_caja"), {"efectivo_real": "150,50"})
        self.assertEqual(respuesta.context["efectivo_real"], Decimal("150.50"))

    def test_no_vende_producto_desactivado(self):
        producto = Producto.objects.create(nombre="Viejo", precio=Decimal("10"), stock=Decimal("5"), activo=False)
        respuesta = self.client.post(reverse("nueva_venta"), {
            "cliente": "", "metodo": "EFECTIVO", "saldo_fiado": "", "metodo_abono": "EFECTIVO",
            "items-TOTAL_FORMS": "1", "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "0", "items-MAX_NUM_FORMS": "1000",
            "items-0-producto": str(producto.pk), "items-0-cantidad": "1",
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Venta.objects.exists())

    def test_contenido_de_usuario_se_escapa(self):
        Cliente.objects.create(nombre='<script>alert("x")</script>')
        respuesta = self.client.get(reverse("clientes"))
        self.assertNotContains(respuesta, '<script>alert("x")</script>')
        self.assertContains(respuesta, "&lt;script&gt;")

    def test_filtros_invalidos_no_rompen(self):
        self.assertEqual(self.client.get(reverse("movimientos"), {"fecha": "2026-13-45"}).status_code, 400)
        self.assertEqual(self.client.get(reverse("movimientos"), {"tipo": "' OR 1=1 --"}).status_code, 200)


def _leer_settings(env_extra, tmpdir):
    """Carga config.settings en un proceso aparte con un entorno controlado."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("DJANGO_")}
    env.update({"DJANGO_SETTINGS_MODULE": "config.settings",
                "DJANGO_SECRET_KEY_FILE": str(Path(tmpdir) / "clave")})
    env.update(env_extra)
    codigo = (
        "import json, django; from django.conf import settings as s; django.setup();"
        "print(json.dumps({k: getattr(s, k, None) for k in ("
        "'DEBUG','ALLOWED_HOSTS','SECURE_SSL_REDIRECT','SESSION_COOKIE_SECURE',"
        "'CSRF_COOKIE_SECURE','SECURE_HSTS_SECONDS','CSRF_COOKIE_HTTPONLY',"
        "'SECURE_PROXY_SSL_HEADER','CSRF_TRUSTED_ORIGINS','SECRET_KEY',"
        "'DATABASES','STATIC_ROOT','STORAGES')}, default=str))"
    )
    resultado = subprocess.run(
        [sys.executable, "-c", codigo], cwd=BASE_DIR, env=env,
        capture_output=True, text=True, timeout=60,
    )
    return resultado


class ConfiguracionProduccionTests(TestCase):
    def test_sin_variables_la_configuracion_es_segura(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = _leer_settings({}, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            cfg = json.loads(r.stdout)
            self.assertFalse(cfg["DEBUG"])
            self.assertNotIn("*", cfg["ALLOWED_HOSTS"])
            self.assertTrue(cfg["SECURE_SSL_REDIRECT"])
            self.assertTrue(cfg["SESSION_COOKIE_SECURE"])
            self.assertTrue(cfg["CSRF_COOKIE_SECURE"])
            self.assertTrue(cfg["CSRF_COOKIE_HTTPONLY"])
            self.assertGreater(cfg["SECURE_HSTS_SECONDS"], 0)
            self.assertIsNone(cfg["SECURE_PROXY_SSL_HEADER"])
            # La clave se genera al azar y se guarda en un archivo local.
            self.assertGreaterEqual(len(cfg["SECRET_KEY"]), 50)
            self.assertEqual((Path(tmp) / "clave").read_text().strip(), cfg["SECRET_KEY"])
            r2 = _leer_settings({}, tmp)
            self.assertEqual(json.loads(r2.stdout)["SECRET_KEY"], cfg["SECRET_KEY"])

    def test_variables_de_produccion(self):
        clave = "Prod-" + "aB3$xY9!kL" * 6
        with tempfile.TemporaryDirectory() as tmp:
            r = _leer_settings({
                "DJANGO_DEBUG": "0", "DJANGO_SECRET_KEY": clave,
                "DJANGO_ALLOWED_HOSTS": "negocio.example.com, www.negocio.example.com",
                "DJANGO_CSRF_TRUSTED_ORIGINS": "https://negocio.example.com",
                "DJANGO_BEHIND_HTTPS_PROXY": "1",
                "DJANGO_SECURE_HSTS_SECONDS": "31536000",
            }, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            cfg = json.loads(r.stdout)
            self.assertEqual(cfg["SECRET_KEY"], clave)
            self.assertEqual(cfg["ALLOWED_HOSTS"], ["negocio.example.com", "www.negocio.example.com"])
            self.assertEqual(cfg["CSRF_TRUSTED_ORIGINS"], ["https://negocio.example.com"])
            self.assertEqual(cfg["SECURE_PROXY_SSL_HEADER"], ["HTTP_X_FORWARDED_PROTO", "https"])
            self.assertEqual(cfg["SECURE_HSTS_SECONDS"], 31536000)
            self.assertFalse((Path(tmp) / "clave").exists())

    def test_configuracion_railway_usa_host_csrf_proxy_y_postgresql(self):
        clave = "Railway-" + "aB3$xY9!kL" * 6
        with tempfile.TemporaryDirectory() as tmp:
            r = _leer_settings({
                "DJANGO_DEBUG": "0",
                "DJANGO_SECRET_KEY": clave,
                "DATABASE_URL": "postgresql://app:secret@postgres.railway.internal:5432/negocio",
                "RAILWAY_PUBLIC_DOMAIN": "negocio-production-b3648808.up.railway.app",
            }, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            cfg = json.loads(r.stdout)
            self.assertFalse(cfg["DEBUG"])
            self.assertEqual(
                cfg["ALLOWED_HOSTS"],
                ["negocio-production-b3648808.up.railway.app"],
            )
            self.assertEqual(
                cfg["CSRF_TRUSTED_ORIGINS"],
                ["https://negocio-production-b3648808.up.railway.app"],
            )
            self.assertEqual(
                cfg["SECURE_PROXY_SSL_HEADER"],
                ["HTTP_X_FORWARDED_PROTO", "https"],
            )
            self.assertEqual(
                cfg["DATABASES"]["default"]["ENGINE"],
                "django.db.backends.postgresql",
            )
            self.assertEqual(
                cfg["DATABASES"]["default"]["HOST"],
                "postgres.railway.internal",
            )

    def test_sin_database_url_se_conserva_sqlite_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = _leer_settings({"DJANGO_DEBUG": "1"}, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            cfg = json.loads(r.stdout)
            self.assertEqual(
                cfg["DATABASES"]["default"]["ENGINE"],
                "django.db.backends.sqlite3",
            )
            self.assertTrue(str(cfg["DATABASES"]["default"]["NAME"]).endswith("db.sqlite3"))

    def test_rechaza_la_clave_de_demo_y_claves_cortas(self):
        with tempfile.TemporaryDirectory() as tmp:
            for clave in ("solo-para-demo-cambiar-antes-de-publicar-8d4f3b5a2c1e", "corta", "k" * 60):
                with self.subTest(clave=clave):
                    r = _leer_settings({"DJANGO_SECRET_KEY": clave}, tmp)
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn("ImproperlyConfigured", r.stderr)

    def test_modo_local_sigue_funcionando_en_la_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = json.loads(_leer_settings({"DJANGO_DEBUG": "1"}, tmp).stdout)
            self.assertTrue(cfg["DEBUG"])
            self.assertEqual(cfg["ALLOWED_HOSTS"], ["*"])
            self.assertFalse(cfg["SECURE_SSL_REDIRECT"])
            self.assertFalse(cfg["SESSION_COOKIE_SECURE"])

    def test_check_deploy_sin_errores_con_configuracion_de_produccion(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("DJANGO_")}
        env.update({
            "DJANGO_DEBUG": "0", "DJANGO_SECRET_KEY": "Deploy-" + "Qw7#Er4%Ty" * 6,
            "DJANGO_ALLOWED_HOSTS": "negocio.example.com",
            "DJANGO_SECURE_HSTS_SECONDS": "31536000",
            "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS": "1",
            "DJANGO_SECURE_HSTS_PRELOAD": "1",
        })
        r = subprocess.run(
            [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
            cwd=BASE_DIR, env=env, capture_output=True, text=True, timeout=120,
        )
        # staticfiles.W004 aparece solo si falta la carpeta static/ (no es de seguridad).
        problemas = [l for l in r.stdout.splitlines() + r.stderr.splitlines()
                     if "(security." in l]
        self.assertEqual(problemas, [], r.stdout + r.stderr)
