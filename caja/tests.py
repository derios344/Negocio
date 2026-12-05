from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from .permisos import asegurar_grupo_encargados
from .forms import MovimientoForm, PagoFiadoForm, VentaForm
from .models import (
    Cliente, Movimiento, PagoFiado, Producto, Reposicion, RetiroMensual, Venta,
)


class VentaTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            username="cajero", password="prueba-segura-123"
        )
        # Estas pruebas cubren el flujo completo, incluidas anulaciones y
        # retiros: el usuario es encargado. Los permisos se prueban aparte.
        self.usuario.groups.add(asegurar_grupo_encargados())
        self.client.force_login(self.usuario)
        self.producto = Producto.objects.create(
            nombre="Producto de prueba", precio=Decimal("1250.50"),
            stock=Decimal("5.00"),
        )
        self.cliente = Cliente.objects.create(nombre="Cliente de prueba")

    @patch("caja.management.commands.crear_usuario.getpass", side_effect=["UnaClaveSegura-2026!", "UnaClaveSegura-2026!"])
    @patch("builtins.input", side_effect=["nuevo_cajero", ""])
    def test_comando_crea_usuario_sin_permisos_administrativos(self, _input, _password):
        output = StringIO()

        call_command("crear_usuario", stdout=output)

        usuario = get_user_model().objects.get(username="nuevo_cajero")
        self.assertFalse(usuario.is_staff)
        self.assertFalse(usuario.is_superuser)
        self.assertIn("creado correctamente", output.getvalue())

    @patch("caja.management.commands.crear_usuario.getpass", side_effect=["73194628", "73194628"])
    @patch("builtins.input", side_effect=["usuario_numerico", ""])
    def test_comando_acepta_contrasena_solo_numerica(self, _input, _password):
        output = StringIO()

        call_command("crear_usuario", stdout=output)

        usuario = get_user_model().objects.get(username="usuario_numerico")
        self.assertTrue(usuario.check_password("73194628"))
        self.assertIn("creado correctamente", output.getvalue())

    @patch("caja.management.commands.crear_usuario.getpass", side_effect=["1234567", "1234567"])
    @patch("builtins.input", side_effect=["usuario_clave_corta", ""])
    def test_comando_sigue_rechazando_contrasena_corta(self, _input, _password):
        with self.assertRaises(CommandError):
            call_command("crear_usuario", stdout=StringIO())
        self.assertFalse(
            get_user_model().objects.filter(username="usuario_clave_corta").exists()
        )

    def datos_venta(self, cantidad="2.00", metodo="EFECTIVO", cliente="", saldo_fiado=""):
        return {
            "cliente": cliente,
            "metodo": metodo,
            "saldo_fiado": saldo_fiado,
            "metodo_abono": "EFECTIVO",
            "items-TOTAL_FORMS": "1",
            "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "0",
            "items-MAX_NUM_FORMS": "1000",
            "items-0-producto": str(self.producto.pk),
            "items-0-cantidad": cantidad,
        }

    def test_pantallas_comerciales_renderizan(self):
        rutas = (
            "dashboard", "productos", "nuevo_producto", "ajustar_stock",
            "clientes", "nuevo_cliente", "ventas", "nueva_venta",
            "movimientos", "cierre_caja", "fiados", "reposicion", "graficas",
        )
        for ruta in rutas:
            with self.subTest(ruta=ruta):
                self.assertEqual(self.client.get(reverse(ruta)).status_code, 200)
        respuesta = self.client.get(reverse("nueva_venta"))
        self.assertContains(respuesta, "¿Cuánto queda debiendo?")
        self.assertContains(respuesta, "id_saldo_fiado")
        self.assertContains(respuesta, "carla.877.rapo.mp")
        self.assertContains(respuesta, 'id="transfer-alias" class="field-help" hidden')
        self.assertEqual(respuesta.context["item_forms"].total_form_count(), 1)

    def test_reposicion_busca_productos_y_actualiza_los_dos_stocks(self):
        producto_producido = Producto.objects.create(
            nombre="Producto elaborado", precio=Decimal("800.00"),
            stock=Decimal("1.00"),
        )
        segundo_producto = Producto.objects.create(
            nombre="Segundo elaborado", precio=Decimal("600.00"),
            stock=Decimal("2.00"),
        )

        respuesta = self.client.post(reverse("reposicion"), {
            "producto_origen": self.producto.pk,
            "cantidad_utilizada": "4.00",
            "producto_destino": producto_producido.pk,
            "cantidad_producida": "10.00",
            "producto_destino_2": segundo_producto.pk,
            "cantidad_producida_2": "3.00",
        })

        self.assertRedirects(respuesta, reverse("reposicion"))
        self.producto.refresh_from_db()
        producto_producido.refresh_from_db()
        segundo_producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("1.00"))
        self.assertEqual(producto_producido.stock, Decimal("11.00"))
        self.assertEqual(segundo_producto.stock, Decimal("5.00"))
        registro = Reposicion.objects.get()
        self.assertEqual(registro.producto_origen, self.producto)
        self.assertEqual(registro.producto_destino, producto_producido)
        self.assertEqual(registro.producto_destino_2, segundo_producto)
        self.assertEqual(registro.cantidad_producida_2, Decimal("3.00"))
        self.assertEqual(registro.creado_por, self.usuario)

    def test_reposicion_sigue_aceptando_un_solo_producto_producido(self):
        producto_producido = Producto.objects.create(
            nombre="Producto elaborado", precio=Decimal("800.00"),
            stock=Decimal("1.00"),
        )

        respuesta = self.client.post(reverse("reposicion"), {
            "producto_origen": self.producto.pk,
            "cantidad_utilizada": "2.00",
            "producto_destino": producto_producido.pk,
            "cantidad_producida": "4.00",
        })

        self.assertRedirects(respuesta, reverse("reposicion"))
        registro = Reposicion.objects.get()
        self.assertIsNone(registro.producto_destino_2)
        self.assertIsNone(registro.cantidad_producida_2)

    def test_reposicion_rechaza_stock_insuficiente_y_producto_repetido(self):
        producto_producido = Producto.objects.create(
            nombre="Producto elaborado", precio=Decimal("800.00"),
            stock=Decimal("1.00"),
        )
        datos = {
            "producto_origen": self.producto.pk,
            "cantidad_utilizada": "6.00",
            "producto_destino": producto_producido.pk,
            "cantidad_producida": "10.00",
        }

        respuesta = self.client.post(reverse("reposicion"), datos)

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Reposicion.objects.exists())
        self.producto.refresh_from_db()
        producto_producido.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("5.00"))
        self.assertEqual(producto_producido.stock, Decimal("1.00"))

        datos.update({
            "producto_origen": self.producto.pk,
            "producto_destino": self.producto.pk,
            "cantidad_utilizada": "1.00",
        })
        respuesta = self.client.post(reverse("reposicion"), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Reposicion.objects.exists())

        producto_dos = Producto.objects.create(
            nombre="Otro elaborado", precio=Decimal("500.00"),
        )
        datos.update({
            "producto_destino": producto_producido.pk,
            "cantidad_utilizada": "1.00",
            "producto_destino_2": producto_dos.pk,
            "cantidad_producida_2": "",
        })
        respuesta = self.client.post(reverse("reposicion"), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Reposicion.objects.exists())

    def test_graficas_muestran_ventas_y_movimientos_de_la_semana(self):
        Venta.objects.create(
            creado_por=self.usuario,
            metodo=Venta.Metodo.EFECTIVO,
            total=Decimal("250.00"),
        )
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.ENTRADA,
            importe=Decimal("250.00"),
            metodo=Movimiento.Metodo.EFECTIVO,
            descripcion="Venta de prueba",
            creado_por=self.usuario,
        )

        respuesta = self.client.get(reverse("graficas"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context["ventas_grafica"]), 7)
        self.assertEqual(
            sum(dia["total"] for dia in respuesta.context["ventas_grafica"]),
            Decimal("250.00"),
        )
        self.assertEqual(
            sum(dia["entradas"] for dia in respuesta.context["movimientos_grafica"]),
            Decimal("250.00"),
        )

    def test_dashboard_calcula_retiro_del_ocho_por_ciento_sobre_saldo_disponible(self):
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.ENTRADA,
            importe=Decimal("1000.00"),
            metodo=Movimiento.Metodo.EFECTIVO,
            creado_por=self.usuario,
        )
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.SALIDA,
            importe=Decimal("200.00"),
            metodo=Movimiento.Metodo.EFECTIVO,
            creado_por=self.usuario,
        )

        with patch("caja.views.timezone.localdate", return_value=date(2026, 10, 10)):
            respuesta = self.client.get(reverse("dashboard"))

        self.assertEqual(respuesta.context["retiro_estimado"], Decimal("64.00"))
        self.assertFalse(respuesta.context["retiro_habilitado"])
        self.assertContains(respuesta, "$64,00")
        self.assertNotContains(respuesta, "Confirmar retiro")

    def test_retiro_mensual_confirmado_se_registra_como_salida_y_reduce_saldo(self):
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.ENTRADA,
            importe=Decimal("1000.00"),
            metodo=Movimiento.Metodo.EFECTIVO,
            creado_por=self.usuario,
        )

        with patch("caja.views.timezone.localdate", return_value=date(2026, 10, 11)):
            respuesta = self.client.post(
                reverse("retiro_mensual"), {"metodo": "TRANSFERENCIA"},
            )

        self.assertRedirects(respuesta, reverse("dashboard"))
        retiro = RetiroMensual.objects.get()
        self.assertEqual(retiro.periodo, date(2026, 10, 1))
        self.assertEqual(retiro.saldo_base, Decimal("1000.00"))
        self.assertEqual(retiro.importe, Decimal("80.00"))
        self.assertEqual(retiro.movimiento.tipo, Movimiento.Tipo.SALIDA)
        self.assertEqual(retiro.movimiento.metodo, Movimiento.Metodo.TRANSFERENCIA)
        self.assertEqual(retiro.movimiento.creado_por, self.usuario)
        anular = self.client.post(
            reverse("anular_movimiento", args=[retiro.movimiento.pk]),
            {"motivo": "Intento de anulación"},
        )
        self.assertRedirects(anular, reverse("movimientos"))
        retiro.movimiento.refresh_from_db()
        self.assertFalse(retiro.movimiento.anulado)
        with patch("caja.views.timezone.localdate", return_value=date(2026, 10, 11)):
            respuesta_dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(respuesta_dashboard.context["saldo_total"], Decimal("920.00"))

    def test_retiro_mensual_solo_se_puede_registrar_una_vez_por_mes(self):
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.ENTRADA,
            importe=Decimal("1000.00"),
            metodo=Movimiento.Metodo.EFECTIVO,
            creado_por=self.usuario,
        )
        with patch("caja.views.timezone.localdate", return_value=date(2026, 10, 11)):
            self.client.post(reverse("retiro_mensual"), {"metodo": "EFECTIVO"})
            segunda_respuesta = self.client.post(
                reverse("retiro_mensual"), {"metodo": "EFECTIVO"},
            )

        self.assertRedirects(segunda_respuesta, reverse("dashboard"))
        self.assertEqual(RetiroMensual.objects.count(), 1)
        self.assertEqual(Movimiento.objects.filter(tipo=Movimiento.Tipo.SALIDA).count(), 1)

    def test_retiro_mensual_rechaza_fecha_temprana_medio_invalido_y_sin_saldo(self):
        with patch("caja.views.timezone.localdate", return_value=date(2026, 10, 10)):
            temprano = self.client.post(
                reverse("retiro_mensual"), {"metodo": "EFECTIVO"},
            )
        self.assertRedirects(temprano, reverse("dashboard"))
        self.assertFalse(RetiroMensual.objects.exists())
        self.assertFalse(Movimiento.objects.exists())

        Movimiento.objects.create(
            tipo=Movimiento.Tipo.ENTRADA,
            importe=Decimal("100.00"),
            metodo=Movimiento.Metodo.EFECTIVO,
            creado_por=self.usuario,
        )
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.SALIDA,
            importe=Decimal("100.00"),
            metodo=Movimiento.Metodo.EFECTIVO,
            creado_por=self.usuario,
        )
        with patch("caja.views.timezone.localdate", return_value=date(2026, 10, 11)):
            medio_invalido = self.client.post(
                reverse("retiro_mensual"), {"metodo": "TARJETA"},
            )
            sin_saldo = self.client.post(
                reverse("retiro_mensual"), {"metodo": "EFECTIVO"},
            )
        self.assertRedirects(medio_invalido, reverse("dashboard"))
        self.assertRedirects(sin_saldo, reverse("dashboard"))
        self.assertFalse(RetiroMensual.objects.exists())
        self.assertEqual(Movimiento.objects.count(), 2)

    def test_ajuste_stock_permite_quitar_existencias(self):
        respuesta = self.client.post(
            reverse("ajustar_stock"),
            {
                "operacion": "QUITAR",
                "producto": self.producto.pk,
                "cantidad": "2.00",
                "motivo": "Corrección de inventario",
            },
        )

        self.assertRedirects(respuesta, reverse("productos"))
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("3.00"))
        ajuste = self.producto.ajustes.get()
        self.assertEqual(ajuste.cantidad, Decimal("-2.00"))

    def test_ajuste_stock_no_permite_quitar_mas_de_lo_disponible(self):
        respuesta = self.client.post(
            reverse("ajustar_stock"),
            {
                "operacion": "QUITAR",
                "producto": self.producto.pk,
                "cantidad": "6.00",
                "motivo": "Corrección de inventario",
            },
        )

        self.assertEqual(respuesta.status_code, 200)
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("5.00"))
        self.assertFalse(self.producto.ajustes.exists())

    def test_ajuste_stock_permanece_aditivo_por_defecto(self):
        respuesta = self.client.post(
            reverse("ajustar_stock"),
            {
                "operacion": "AGREGAR",
                "producto": self.producto.pk,
                "cantidad": "2.00",
                "motivo": "Ingreso de mercadería",
            },
        )

        self.assertRedirects(respuesta, reverse("productos"))
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("7.00"))

    def test_medios_de_pago_son_efectivo_o_transferencia_y_rechaza_tarjeta(self):
        self.assertEqual(
            [value for value, _ in VentaForm().fields["metodo"].choices if value],
            ["EFECTIVO", "TRANSFERENCIA", "FIADO"],
        )
        self.assertEqual(
            [value for value, _ in PagoFiadoForm().fields["metodo"].choices if value],
            ["EFECTIVO", "TRANSFERENCIA"],
        )
        self.assertEqual(
            [value for value, _ in MovimientoForm().fields["metodo"].choices if value],
            ["EFECTIVO", "TRANSFERENCIA"],
        )

        venta_tarjeta = self.client.post(
            reverse("nueva_venta"), self.datos_venta(metodo="TARJETA")
        )
        self.assertEqual(venta_tarjeta.status_code, 200)
        self.assertFalse(Venta.objects.exists())

        self.client.post(
            reverse("nueva_venta"),
            self.datos_venta(metodo="FIADO", cliente=str(self.cliente.pk)),
        )
        venta_fiada = Venta.objects.get()
        abono_tarjeta = self.client.post(
            reverse("pagar_fiado", args=[venta_fiada.pk]),
            {"importe": "100.00", "metodo": "TARJETA"},
        )
        self.assertRedirects(abono_tarjeta, reverse("fiados"))
        self.assertFalse(PagoFiado.objects.exists())

        movimiento_tarjeta = self.client.post(
            reverse("nuevo_movimiento"),
            {
                "tipo": "ENTRADA",
                "importe": "100.00",
                "metodo": "TARJETA",
                "descripcion": "Intento de pago con tarjeta",
            },
        )
        self.assertEqual(movimiento_tarjeta.status_code, 200)
        self.assertFalse(Movimiento.objects.exists())

    def test_venta_descuenta_stock_y_registra_ingreso_en_caja(self):
        respuesta = self.client.post(reverse("nueva_venta"), self.datos_venta())

        self.assertRedirects(respuesta, reverse("ventas"))
        venta = Venta.objects.get()
        self.producto.refresh_from_db()
        self.assertEqual(venta.total, Decimal("2501.00"))
        self.assertEqual(self.producto.stock, Decimal("3.00"))
        self.assertEqual(Movimiento.objects.get(venta=venta).importe, venta.total)

    def test_no_permite_vender_mas_stock_disponible(self):
        respuesta = self.client.post(
            reverse("nueva_venta"), self.datos_venta(cantidad="6.00")
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Venta.objects.exists())
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("5.00"))
        self.assertFalse(Movimiento.objects.exists())

    def test_valida_stock_combinado_si_el_producto_se_repite(self):
        datos = self.datos_venta(cantidad="3.00")
        datos.update({
            "items-TOTAL_FORMS": "2",
            "items-1-producto": str(self.producto.pk),
            "items-1-cantidad": "3.00",
        })

        respuesta = self.client.post(reverse("nueva_venta"), datos)

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Venta.objects.exists())
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("5.00"))

    def test_venta_permite_eliminar_un_producto_erroneo_y_vender_el_restante(self):
        segundo_producto = Producto.objects.create(
            nombre="Segundo producto", precio=Decimal("300.00"),
            stock=Decimal("4.00"),
        )
        datos = self.datos_venta(cantidad="1.00")
        datos.update({
            "items-TOTAL_FORMS": "2",
            "items-0-DELETE": "on",
            "items-1-producto": str(segundo_producto.pk),
            "items-1-cantidad": "2.00",
        })

        respuesta = self.client.post(reverse("nueva_venta"), datos)

        self.assertRedirects(respuesta, reverse("ventas"))
        venta = Venta.objects.get()
        self.assertEqual(venta.total, Decimal("600.00"))
        self.assertEqual(venta.items.count(), 1)
        self.assertEqual(venta.items.get().producto, segundo_producto)
        self.producto.refresh_from_db()
        segundo_producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("5.00"))
        self.assertEqual(segundo_producto.stock, Decimal("2.00"))

    def test_venta_rechaza_eliminar_el_unico_producto(self):
        datos = self.datos_venta()
        datos["items-0-DELETE"] = "on"

        respuesta = self.client.post(reverse("nueva_venta"), datos)

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Venta.objects.exists())
        self.assertFalse(Movimiento.objects.exists())
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("5.00"))

    def test_anular_venta_restaura_stock_y_anula_ingreso(self):
        self.client.post(reverse("nueva_venta"), self.datos_venta())
        venta = Venta.objects.get()

        ruta = reverse("anular_venta", args=[venta.pk])
        respuesta = self.client.post(ruta, {"motivo": "Venta duplicada"})

        self.assertRedirects(respuesta, reverse("ventas"))
        venta.refresh_from_db()
        self.producto.refresh_from_db()
        movimiento = Movimiento.objects.get(venta=venta)
        self.assertTrue(venta.anulada)
        self.assertTrue(movimiento.anulado)
        self.assertEqual(self.producto.stock, Decimal("5.00"))
        self.assertEqual(movimiento.motivo_anulacion, "Venta duplicada")
        self.client.post(ruta, {"motivo": "Intento repetido"})
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("5.00"))

    def test_historial_conserva_nombre_del_producto_vendido(self):
        self.client.post(reverse("nueva_venta"), self.datos_venta())
        Producto.objects.filter(pk=self.producto.pk).update(nombre="Nombre actualizado")

        respuesta = self.client.get(reverse("ventas"))

        self.assertContains(respuesta, "Producto de prueba")
        self.assertNotContains(respuesta, "2.00 × Nombre actualizado")

    def test_venta_fiada_requiere_cliente_y_no_suma_caja_hasta_cobrar(self):
        datos = self.datos_venta(metodo="FIADO")
        respuesta = self.client.post(reverse("nueva_venta"), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Venta.objects.exists())

        datos["cliente"] = str(self.cliente.pk)
        respuesta = self.client.post(reverse("nueva_venta"), datos)

        self.assertRedirects(respuesta, reverse("ventas"))
        venta = Venta.objects.get()
        self.assertEqual(venta.metodo, Venta.Metodo.FIADO)
        self.assertFalse(Movimiento.objects.exists())
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("3.00"))

    def test_venta_fiada_permite_definir_deuda_y_cobra_diferencia_en_el_momento(self):
        datos = self.datos_venta(
            metodo="FIADO", cliente=str(self.cliente.pk), saldo_fiado="1000.00"
        )

        respuesta = self.client.post(reverse("nueva_venta"), datos)

        self.assertRedirects(respuesta, reverse("ventas"))
        venta = Venta.objects.get()
        pago = PagoFiado.objects.get(venta=venta)
        movimiento = Movimiento.objects.get(venta=venta)
        self.assertEqual(venta.total, Decimal("2501.00"))
        self.assertEqual(venta.saldo_fiado, Decimal("1000.00"))
        self.assertEqual(pago.importe, Decimal("1501.00"))
        self.assertEqual(movimiento.importe, Decimal("1501.00"))
        self.assertEqual(movimiento.metodo, Movimiento.Metodo.EFECTIVO)

    def test_rechaza_deuda_mayor_al_total_sin_guardar_venta_ni_bajar_stock(self):
        datos = self.datos_venta(
            metodo="FIADO", cliente=str(self.cliente.pk), saldo_fiado="2501.01"
        )

        respuesta = self.client.post(reverse("nueva_venta"), datos)

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Venta.objects.exists())
        self.assertFalse(PagoFiado.objects.exists())
        self.assertFalse(Movimiento.objects.exists())
        self.producto.refresh_from_db()
        self.assertEqual(self.producto.stock, Decimal("5.00"))

    def test_abonos_parciales_actualizan_caja_y_saldo_pendiente(self):
        datos = self.datos_venta(metodo="FIADO", cliente=str(self.cliente.pk))
        self.client.post(reverse("nueva_venta"), datos)
        venta = Venta.objects.get()

        respuesta = self.client.post(
            reverse("pagar_fiado", args=[venta.pk]),
            {"importe": "1000.00", "metodo": "TRANSFERENCIA"},
        )
        self.assertRedirects(respuesta, reverse("fiados"))
        pago = PagoFiado.objects.get(venta=venta)
        movimiento = Movimiento.objects.get(venta=venta)
        self.assertEqual(pago.importe, Decimal("1000.00"))
        self.assertEqual(movimiento.importe, pago.importe)
        self.assertEqual(venta.saldo_fiado, Decimal("1501.00"))
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.SALIDA,
            importe=Decimal("100.00"),
            metodo=Movimiento.Metodo.EFECTIVO,
            descripcion="Gasto de prueba",
            creado_por=self.usuario,
        )

        respuesta = self.client.get(reverse("dashboard"))
        self.assertEqual(respuesta.context["saldo_total"], Decimal("900.00"))
        self.assertEqual(respuesta.context["ventas_semana"], Decimal("2501.00"))
        self.assertEqual(respuesta.context["ventas_mes"], Decimal("2501.00"))
        self.assertEqual(respuesta.context["fiado_pendiente"], Decimal("1501.00"))
        self.assertContains(self.client.get(reverse("fiados")), "Cliente de prueba")
        self.assertContains(self.client.get(reverse("ventas")), "Fiado")

    def test_abono_no_puede_superar_saldo_y_no_puede_anular_venta_pagada(self):
        datos = self.datos_venta(metodo="FIADO", cliente=str(self.cliente.pk))
        self.client.post(reverse("nueva_venta"), datos)
        venta = Venta.objects.get()

        respuesta = self.client.post(
            reverse("pagar_fiado", args=[venta.pk]),
            {"importe": "2501.01", "metodo": "EFECTIVO"},
        )
        self.assertRedirects(respuesta, reverse("fiados"))
        self.assertFalse(PagoFiado.objects.exists())
        self.assertFalse(Movimiento.objects.exists())

        self.client.post(
            reverse("pagar_fiado", args=[venta.pk]),
            {"importe": "1.00", "metodo": "EFECTIVO"},
        )
        self.client.post(
            reverse("anular_venta", args=[venta.pk]),
            {"motivo": "Se solicita anulación"},
        )
        venta.refresh_from_db()
        self.producto.refresh_from_db()
        self.assertFalse(venta.anulada)
        self.assertEqual(self.producto.stock, Decimal("3.00"))
