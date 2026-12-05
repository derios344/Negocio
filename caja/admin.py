from django.contrib import admin
from .models import (
    AjusteStock, Cliente, ItemVenta, Movimiento, PagoFiado, Producto, Reposicion,
    RetiroMensual, Venta,
)


class SoloLecturaMixin:
    """Registros contables/auditables: se consultan en el admin pero no se
    crean, editan ni borran desde ahí (eso saltearía stock, caja e historial).
    Las anulaciones se hacen desde la aplicación, que deja el motivo y el autor."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(Movimiento)
class MovimientoAdmin(SoloLecturaMixin, admin.ModelAdmin):
    list_display = ("fecha", "tipo", "importe", "metodo", "descripcion", "creado_por", "anulado")
    list_filter = ("tipo", "metodo", "anulado", "fecha")
    search_fields = ("descripcion", "creado_por__username")
    readonly_fields = ("fecha", "creado_por", "anulado_por", "fecha_anulacion")
    date_hierarchy = "fecha"


@admin.register(RetiroMensual)
class RetiroMensualAdmin(SoloLecturaMixin, admin.ModelAdmin):
    list_display = ("periodo", "saldo_base", "importe", "movimiento")
    readonly_fields = ("periodo", "saldo_base", "importe", "movimiento")


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "codigo", "precio", "stock", "stock_minimo", "activo")
    # El stock solo cambia por ventas, reposiciones o ajustes auditados.
    readonly_fields = ("stock",)

    def has_delete_permission(self, request, obj=None):
        return False
    list_filter = ("activo",)
    search_fields = ("nombre", "codigo")


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ("nombre", "telefono", "email")
    search_fields = ("nombre", "telefono", "email")


class ItemVentaInline(SoloLecturaMixin, admin.TabularInline):
    model = ItemVenta
    extra = 0
    readonly_fields = ("producto", "cantidad", "precio_unitario")
    can_delete = False


@admin.register(Venta)
class VentaAdmin(SoloLecturaMixin, admin.ModelAdmin):
    list_display = ("id", "fecha", "cliente", "total", "metodo", "creado_por", "anulada")
    list_filter = ("metodo", "anulada", "fecha")
    readonly_fields = ("fecha", "cliente", "creado_por", "metodo", "total", "anulada", "motivo_anulacion")
    inlines = [ItemVentaInline]


@admin.register(AjusteStock)
class AjusteStockAdmin(SoloLecturaMixin, admin.ModelAdmin):
    list_display = ("fecha", "producto", "cantidad", "motivo", "creado_por")
    readonly_fields = ("fecha", "producto", "cantidad", "motivo", "creado_por")


@admin.register(Reposicion)
class ReposicionAdmin(SoloLecturaMixin, admin.ModelAdmin):
    list_display = (
        "fecha", "producto_origen", "cantidad_utilizada",
        "producto_destino", "cantidad_producida",
        "producto_destino_2", "cantidad_producida_2", "creado_por",
    )
    readonly_fields = (
        "fecha", "producto_origen", "cantidad_utilizada",
        "producto_destino", "cantidad_producida",
        "producto_destino_2", "cantidad_producida_2", "creado_por",
    )
    list_filter = ("fecha",)
    date_hierarchy = "fecha"


@admin.register(PagoFiado)
class PagoFiadoAdmin(SoloLecturaMixin, admin.ModelAdmin):
    list_display = ("fecha", "venta", "importe", "metodo", "creado_por")
    list_filter = ("metodo", "fecha")
    readonly_fields = ("fecha", "venta", "importe", "metodo", "creado_por")
