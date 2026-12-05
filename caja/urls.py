from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("graficas/", views.graficas, name="graficas"),
    path("reposicion/", views.nueva_reposicion, name="reposicion"),
    path("movimientos/", views.movimientos, name="movimientos"),
    path("movimientos/nuevo/", views.nuevo_movimiento, name="nuevo_movimiento"),
    path("retiro-mensual/", views.retirar_porcentaje_mensual, name="retiro_mensual"),
    path("movimientos/<int:pk>/anular/", views.anular_movimiento, name="anular_movimiento"),
    path("caja/cierre/", views.cierre_caja, name="cierre_caja"),
    path("productos/", views.productos, name="productos"),
    path("productos/nuevo/", views.nuevo_producto, name="nuevo_producto"),
    path("productos/<int:pk>/editar/", views.editar_producto, name="editar_producto"),
    path("productos/ajustar-stock/", views.nuevo_ajuste_stock, name="ajustar_stock"),
    path("clientes/", views.clientes, name="clientes"),
    path("clientes/nuevo/", views.nuevo_cliente, name="nuevo_cliente"),
    path("ventas/", views.ventas, name="ventas"),
    path("ventas/nueva/", views.nueva_venta, name="nueva_venta"),
    path("ventas/<int:pk>/anular/", views.anular_venta, name="anular_venta"),
    path("fiados/", views.fiados, name="fiados"),
    path("fiados/<int:pk>/abonar/", views.pagar_fiado, name="pagar_fiado"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
]
