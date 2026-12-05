from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
import hashlib
import logging

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import DecimalField, F, Q, Sum, Value
from django.forms import inlineformset_factory
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST
from django.db.models.functions import Coalesce
from django.db.models.functions import TruncDate

from .forms import (
    AjusteStockForm, AnularMovimientoForm, CierreCajaForm, ClienteForm, EditarProductoForm,
    ItemVentaForm, MovimientoForm, PagoFiadoForm, ProductoForm, ReposicionForm, VentaForm,
)
from .models import (
    Cliente, ItemVenta, Movimiento, PagoFiado, Producto, Reposicion, RetiroMensual, Venta,
)
from .permisos import (
    PERM_AJUSTAR_STOCK, PERM_ANULAR_MOVIMIENTO, PERM_ANULAR_VENTA,
    PERM_EDITAR_PRODUCTO, PERM_RETIRO_MENSUAL, requiere_permiso,
)

logger = logging.getLogger("caja.seguridad")


ItemVentaFormSet = inlineformset_factory(
    Venta, ItemVenta, form=ItemVentaForm, extra=0, can_delete=True,
    min_num=1, validate_min=True,
)


def _rango_hoy():
    ahora = timezone.localtime()
    inicio_local = timezone.make_aware(datetime.combine(ahora.date(), time.min))
    fin_local = inicio_local + timedelta(days=1)
    return inicio_local, fin_local


def _rango_periodo():
    hoy = timezone.localdate()
    inicio_semana = hoy - timedelta(days=hoy.weekday())
    inicio_mes = hoy.replace(day=1)
    inicio_semana = timezone.make_aware(datetime.combine(inicio_semana, time.min))
    inicio_mes = timezone.make_aware(datetime.combine(inicio_mes, time.min))
    fin = timezone.make_aware(datetime.combine(hoy + timedelta(days=1), time.min))
    return inicio_semana, inicio_mes, fin


def _sumar(queryset, tipo=None, metodo=None):
    if tipo:
        queryset = queryset.filter(tipo=tipo)
    if metodo:
        queryset = queryset.filter(metodo=metodo)
    return queryset.aggregate(total=Sum("importe"))["total"] or Decimal("0.00")


def _totales(queryset):
    activos = queryset.filter(anulado=False)
    return {
        "entradas": _sumar(activos, Movimiento.Tipo.ENTRADA),
        "salidas": _sumar(activos, Movimiento.Tipo.SALIDA),
        "efectivo_entradas": _sumar(activos, Movimiento.Tipo.ENTRADA, Movimiento.Metodo.EFECTIVO),
        "efectivo_salidas": _sumar(activos, Movimiento.Tipo.SALIDA, Movimiento.Metodo.EFECTIVO),
        "transferencias_entradas": _sumar(activos, Movimiento.Tipo.ENTRADA, Movimiento.Metodo.TRANSFERENCIA),
        "transferencias_salidas": _sumar(activos, Movimiento.Tipo.SALIDA, Movimiento.Metodo.TRANSFERENCIA),
        "neto": _sumar(activos, Movimiento.Tipo.ENTRADA) - _sumar(activos, Movimiento.Tipo.SALIDA),
        "efectivo_neto": _sumar(activos, Movimiento.Tipo.ENTRADA, Movimiento.Metodo.EFECTIVO)
        - _sumar(activos, Movimiento.Tipo.SALIDA, Movimiento.Metodo.EFECTIVO),
    }


@login_required
def dashboard(request):
    inicio, fin = _rango_hoy()
    inicio_semana, inicio_mes, fin_periodo = _rango_periodo()
    hoy = Movimiento.objects.filter(fecha__gte=inicio, fecha__lt=fin)
    totales = _totales(hoy)
    recientes = Movimiento.objects.select_related("creado_por").filter(fecha__gte=inicio, fecha__lt=fin)[:8]
    productos_bajos = Producto.objects.filter(activo=True, stock__lte=F("stock_minimo")).count()
    saldo_total = _totales(Movimiento.objects.all())["neto"]
    ventas_activas = Venta.objects.filter(anulada=False)
    fiados_abiertos = _fiados_abiertos()
    fiado_pendiente = fiados_abiertos.aggregate(total=Sum(F("total") - F("importe_pagado")))["total"] or Decimal("0.00")
    periodo_retiro = timezone.localdate().replace(day=1)
    retiro_mensual = RetiroMensual.objects.filter(periodo=periodo_retiro).first()
    retiro_estimado = (
        max(saldo_total, Decimal("0.00")) * Decimal("0.08")
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return render(request, "caja/dashboard.html", {
        "totales": totales, "recientes": recientes, "fecha_hoy": timezone.localdate(),
        "ventas_hoy": Venta.objects.filter(fecha__gte=inicio, fecha__lt=fin, anulada=False).count(),
        "productos_bajos": productos_bajos,
        "saldo_total": saldo_total,
        "ventas_semana": ventas_activas.filter(fecha__gte=inicio_semana, fecha__lt=fin_periodo).aggregate(total=Sum("total"))["total"] or Decimal("0.00"),
        "ventas_mes": ventas_activas.filter(fecha__gte=inicio_mes, fecha__lt=fin_periodo).aggregate(total=Sum("total"))["total"] or Decimal("0.00"),
        "fiados_abiertos": fiados_abiertos.count(),
        "fiado_pendiente": fiado_pendiente,
        "retiro_mensual": retiro_mensual,
        "retiro_estimado": retiro_estimado,
        "retiro_habilitado": timezone.localdate().day >= 11 and retiro_mensual is None,
    })


@login_required
def graficas(request):
    hoy = timezone.localdate()
    dias = [hoy - timedelta(days=delta) for delta in range(6, -1, -1)]
    inicio = timezone.make_aware(datetime.combine(dias[0], time.min))
    fin = timezone.make_aware(datetime.combine(hoy + timedelta(days=1), time.min))
    ventas_por_dia = {
        fila["dia"]: fila["total"]
        for fila in Venta.objects.filter(
            anulada=False, fecha__gte=inicio, fecha__lt=fin,
        ).annotate(
            dia=TruncDate("fecha", tzinfo=timezone.get_current_timezone()),
        ).values("dia").annotate(total=Sum("total"))
    }
    movimientos_por_dia = {}
    movimientos = Movimiento.objects.filter(
        anulado=False, fecha__gte=inicio, fecha__lt=fin,
    ).annotate(
        dia=TruncDate("fecha", tzinfo=timezone.get_current_timezone()),
    ).values("dia", "tipo").annotate(total=Sum("importe"))
    for fila in movimientos:
        movimientos_por_dia[(fila["dia"], fila["tipo"])] = fila["total"]

    ventas_grafica = [
        {"etiqueta": dia.strftime("%d/%m"), "total": ventas_por_dia.get(dia, Decimal("0.00"))}
        for dia in dias
    ]
    movimientos_grafica = [
        {
            "etiqueta": dia.strftime("%d/%m"),
            "entradas": movimientos_por_dia.get((dia, Movimiento.Tipo.ENTRADA), Decimal("0.00")),
            "salidas": movimientos_por_dia.get((dia, Movimiento.Tipo.SALIDA), Decimal("0.00")),
        }
        for dia in dias
    ]
    max_ventas = max((dia["total"] for dia in ventas_grafica), default=Decimal("0.00"))
    max_movimientos = max(
        (max(dia["entradas"], dia["salidas"]) for dia in movimientos_grafica),
        default=Decimal("0.00"),
    )
    for dia in ventas_grafica:
        dia["altura"] = _altura_grafico(dia["total"], max_ventas)
    for dia in movimientos_grafica:
        dia["altura_entradas"] = _altura_grafico(dia["entradas"], max_movimientos)
        dia["altura_salidas"] = _altura_grafico(dia["salidas"], max_movimientos)

    productos = list(Producto.objects.filter(activo=True).order_by("-stock", "nombre")[:8])
    max_stock = max((producto.stock for producto in productos), default=Decimal("0.00"))
    for producto in productos:
        producto.altura_grafica = _altura_grafico(producto.stock, max_stock)

    return render(request, "caja/graficas.html", {
        "ventas_grafica": ventas_grafica,
        "movimientos_grafica": movimientos_grafica,
        "productos_grafica": productos,
    })


def _altura_grafico(valor, maximo):
    if not valor or not maximo:
        return 0
    return max(5, int(valor * 100 / maximo))


def _fiados_abiertos():
    return (
        Venta.objects.filter(metodo=Venta.Metodo.FIADO, anulada=False)
        .select_related("cliente", "creado_por")
        .annotate(
            importe_pagado=Coalesce(
                Sum("pagos_fiado__importe"),
                Value(Decimal("0.00")),
                output_field=DecimalField(max_digits=12, decimal_places=2),
            )
        )
        .filter(total__gt=F("importe_pagado"))
    )


@login_required
def movimientos(request):
    qs = Movimiento.objects.select_related(
        "creado_por", "anulado_por", "retiro_mensual",
    )
    tipo = request.GET.get("tipo", "")
    metodo = request.GET.get("metodo", "")
    fecha = request.GET.get("fecha", "")
    if tipo in Movimiento.Tipo.values:
        qs = qs.filter(tipo=tipo)
    if metodo in Movimiento.Metodo.values:
        qs = qs.filter(metodo=metodo)
    if fecha:
        try:
            fecha_obj = datetime.strptime(fecha, "%Y-%m-%d").date()
            inicio = timezone.make_aware(datetime.combine(fecha_obj, time.min))
            qs = qs.filter(fecha__gte=inicio, fecha__lt=inicio + timedelta(days=1))
        except ValueError:
            return HttpResponseBadRequest("Fecha inválida.")
    return render(request, "caja/movimientos.html", {
        "movimientos": qs[:250], "tipo_seleccionado": tipo,
        "metodo_seleccionado": metodo, "fecha_seleccionada": fecha,
        "tipos": Movimiento.Tipo.choices, "metodos": Movimiento.Metodo.choices,
    })


@login_required
def nuevo_movimiento(request):
    if request.method == "POST":
        form = MovimientoForm(request.POST)
        if form.is_valid():
            movimiento = form.save(commit=False)
            movimiento.creado_por = request.user
            movimiento.save()
            messages.success(request, "Movimiento registrado correctamente.")
            return redirect("dashboard")
    else:
        initial_tipo = request.GET.get("tipo", "")
        if initial_tipo not in Movimiento.Tipo.values:
            initial_tipo = ""
        form = MovimientoForm(initial={"tipo": initial_tipo})
    return render(request, "caja/nuevo_movimiento.html", {"form": form})


@login_required
@require_POST
@requiere_permiso(PERM_RETIRO_MENSUAL, "dashboard")
def retirar_porcentaje_mensual(request):
    hoy = timezone.localdate()
    if hoy.day < 11:
        messages.error(request, "El retiro mensual se puede confirmar a partir del día 11.")
        return redirect("dashboard")

    metodo = request.POST.get("metodo", "")
    if metodo not in Movimiento.Metodo.values:
        messages.error(request, "Elegí un medio de pago válido para el retiro.")
        return redirect("dashboard")

    periodo = hoy.replace(day=1)
    try:
        with transaction.atomic():
            if RetiroMensual.objects.filter(periodo=periodo).exists():
                messages.info(request, "El retiro mensual de este mes ya fue registrado.")
                return redirect("dashboard")

            saldo_base = _totales(Movimiento.objects.all())["neto"]
            importe = (
                max(saldo_base, Decimal("0.00")) * Decimal("0.08")
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if importe <= 0:
                messages.error(request, "No hay saldo disponible para registrar un retiro.")
                return redirect("dashboard")

            movimiento = Movimiento.objects.create(
                tipo=Movimiento.Tipo.SALIDA,
                importe=importe,
                metodo=metodo,
                descripcion=f"Retiro mensual 8% · {periodo:%m/%Y}",
                creado_por=request.user,
            )
            RetiroMensual.objects.create(
                periodo=periodo,
                saldo_base=saldo_base,
                importe=importe,
                movimiento=movimiento,
            )
    except IntegrityError:
        if not RetiroMensual.objects.filter(periodo=periodo).exists():
            raise
        messages.info(request, "El retiro mensual de este mes ya fue registrado.")
        return redirect("dashboard")

    messages.success(
        request,
        f"Retiro mensual de ${importe:.2f} registrado como salida de caja.",
    )
    return redirect("dashboard")


@login_required
@require_POST
@requiere_permiso(PERM_ANULAR_MOVIMIENTO, "movimientos")
def anular_movimiento(request, pk):
    movimiento = get_object_or_404(Movimiento, pk=pk)
    if movimiento.venta_id:
        messages.error(request, "Las ventas se anulan desde el historial de ventas para restaurar el stock.")
        return redirect("ventas")
    if RetiroMensual.objects.filter(movimiento=movimiento).exists():
        messages.error(request, "Los retiros mensuales no se pueden anular desde movimientos.")
        return redirect("movimientos")
    if movimiento.anulado:
        messages.info(request, "Este movimiento ya estaba anulado.")
        return redirect("movimientos")
    form = AnularMovimientoForm(request.POST)
    if form.is_valid():
        movimiento.anulado = True
        movimiento.motivo_anulacion = form.cleaned_data["motivo"]
        movimiento.anulado_por = request.user
        movimiento.fecha_anulacion = timezone.now()
        movimiento.save(update_fields=["anulado", "motivo_anulacion", "anulado_por", "fecha_anulacion"])
        messages.success(request, "Movimiento anulado; se conservó el historial.")
    else:
        messages.error(request, "Escribí un motivo válido para anular el movimiento.")
    return redirect("movimientos")


@login_required
def cierre_caja(request):
    inicio, fin = _rango_hoy()
    totales = _totales(Movimiento.objects.filter(fecha__gte=inicio, fecha__lt=fin))
    efectivo_real = None
    diferencia = None
    error = ""
    if request.method == "POST":
        datos = request.POST.copy()
        datos["efectivo_real"] = datos.get("efectivo_real", "").strip().replace(",", ".")
        form = CierreCajaForm(datos)
        if form.is_valid():
            efectivo_real = form.cleaned_data["efectivo_real"]
            diferencia = efectivo_real - totales["efectivo_neto"]
        else:
            error = "Ingresá un importe válido, igual o mayor que cero."
    return render(request, "caja/cierre.html", {
        "totales": totales, "efectivo_real": efectivo_real,
        "diferencia": diferencia, "error": error,
    })


@login_required
def productos(request):
    qs = Producto.objects.all()
    busqueda = request.GET.get("q", "").strip()
    if busqueda:
        qs = qs.filter(Q(nombre__icontains=busqueda) | Q(codigo__icontains=busqueda))
    return render(request, "caja/productos.html", {
        "productos": qs, "busqueda": busqueda,
        "productos_bajos": Producto.objects.filter(activo=True, stock__lte=F("stock_minimo")).count(),
    })


@login_required
def nuevo_producto(request):
    form = ProductoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Producto agregado al catálogo.")
        return redirect("productos")
    return render(request, "caja/formulario.html", {"form": form, "titulo": "Nuevo producto", "volver": "productos"})


@login_required
@requiere_permiso(PERM_EDITAR_PRODUCTO, "productos")
def editar_producto(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    form = EditarProductoForm(request.POST or None, instance=producto)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Producto actualizado.")
        return redirect("productos")
    return render(request, "caja/formulario.html", {
        "form": form, "titulo": "Editar producto", "volver": "productos",
    })


@login_required
@requiere_permiso(PERM_AJUSTAR_STOCK, "productos")
def nuevo_ajuste_stock(request):
    form = AjusteStockForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ajuste = form.save(commit=False)
        if form.cleaned_data["operacion"] == "QUITAR":
            ajuste.cantidad = -ajuste.cantidad
        with transaction.atomic():
            producto = Producto.objects.select_for_update().get(pk=ajuste.producto_id)
            stock_invalido = producto.stock + ajuste.cantidad < 0
            if not stock_invalido:
                producto.stock += ajuste.cantidad
                producto.save(update_fields=["stock"])
                ajuste.creado_por = request.user
                ajuste.save()
        if stock_invalido:
            form.add_error("cantidad", "No se puede quitar más stock del disponible.")
        else:
            messages.success(request, "Stock actualizado y ajuste registrado.")
            return redirect("productos")
    return render(request, "caja/formulario.html", {"form": form, "titulo": "Ajustar stock", "volver": "productos"})


@login_required
def nueva_reposicion(request):
    form = ReposicionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        reposicion = form.save(commit=False)
        ids = sorted({
            reposicion.producto_origen_id,
            reposicion.producto_destino_id,
            *([reposicion.producto_destino_2_id] if reposicion.producto_destino_2_id else []),
        })
        with transaction.atomic():
            productos = {
                producto.pk: producto
                for producto in Producto.objects.select_for_update().filter(pk__in=ids).order_by("pk")
            }
            if len(productos) != len(set(ids)):
                form.add_error(None, "Uno de los productos ya no existe; volvé a elegirlos.")
            else:
                origen = productos[reposicion.producto_origen_id]
                destino = productos[reposicion.producto_destino_id]
                destino_2 = (
                    productos.get(reposicion.producto_destino_2_id)
                    if reposicion.producto_destino_2_id else None
                )
                destinos = [destino] + ([destino_2] if destino_2 else [])
                if not origen.activo or any(not producto.activo for producto in destinos):
                    form.add_error(None, "Los productos deben estar activos para registrar la reposición.")
                elif origen.stock < reposicion.cantidad_utilizada:
                    form.add_error(
                        "cantidad_utilizada",
                        f"Stock insuficiente: hay {origen.stock:.2f} disponibles.",
                    )
                else:
                    origen.stock -= reposicion.cantidad_utilizada
                    destino.stock += reposicion.cantidad_producida
                    origen.save(update_fields=["stock"])
                    destino.save(update_fields=["stock"])
                    if destino_2:
                        destino_2.stock += reposicion.cantidad_producida_2
                        destino_2.save(update_fields=["stock"])
                    reposicion.creado_por = request.user
                    reposicion.save()
        if not form.errors:
            detalle = (
                f"{reposicion.cantidad_producida:.2f} de {destino.nombre}"
                + (
                    f" y {reposicion.cantidad_producida_2:.2f} de {destino_2.nombre}"
                    if destino_2 else ""
                )
            )
            messages.success(request, f"Reposición registrada: {detalle}.")
            return redirect("reposicion")
    historial = Reposicion.objects.select_related(
        "producto_origen", "producto_destino", "producto_destino_2", "creado_por",
    )[:30]
    return render(request, "caja/reposicion.html", {"form": form, "historial": historial})


@login_required
def clientes(request):
    busqueda = request.GET.get("q", "").strip()
    qs = Cliente.objects.prefetch_related("ventas")
    if busqueda:
        qs = qs.filter(Q(nombre__icontains=busqueda) | Q(telefono__icontains=busqueda))
    return render(request, "caja/clientes.html", {"clientes": qs, "busqueda": busqueda})


@login_required
def nuevo_cliente(request):
    form = ClienteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Cliente agregado.")
        return redirect("clientes")
    return render(request, "caja/formulario.html", {"form": form, "titulo": "Nuevo cliente", "volver": "clientes"})


@login_required
def ventas(request):
    return render(request, "caja/ventas.html", {
        "ventas": Venta.objects.select_related("cliente", "creado_por")
        .prefetch_related("items__producto")
        .annotate(
            importe_pagado=Coalesce(
                Sum("pagos_fiado__importe"),
                Value(Decimal("0.00")),
                output_field=DecimalField(max_digits=12, decimal_places=2),
            )
        )[:250],
    })


@login_required
def nueva_venta(request):
    form = VentaForm(request.POST or None)
    item_forms = ItemVentaFormSet(request.POST or None, prefix="items")
    if request.method == "POST" and form.is_valid() and item_forms.is_valid():
        items = [
            item_form.cleaned_data
            for item_form in item_forms.forms
            if item_form.cleaned_data and not item_form.cleaned_data.get("DELETE")
        ]
        if not items:
            messages.error(request, "Agregá al menos un producto a la venta.")
        else:
            cantidades = {}
            for item in items:
                producto = item["producto"]
                cantidades[producto.pk] = cantidades.get(producto.pk, Decimal("0")) + item["cantidad"]
            saldo_invalido = False
            with transaction.atomic():
                productos_actuales = {
                    p.pk: p for p in Producto.objects.select_for_update().filter(pk__in=cantidades)
                }
                sin_stock = [
                    p.nombre for pk, p in productos_actuales.items()
                    if not p.activo or p.stock < cantidades[pk]
                ] + (
                    ["un producto que ya no existe"]
                    if len(productos_actuales) != len(cantidades) else []
                )
                if not sin_stock:
                    total = sum(
                        (
                            (item["cantidad"] * productos_actuales[item["producto"].pk].precio)
                            .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                            for item in items
                        ),
                        Decimal("0.00"),
                    )
                    saldo_fiado = form.cleaned_data.get("saldo_fiado")
                    es_fiado = form.cleaned_data["metodo"] == Venta.Metodo.FIADO
                    if es_fiado and saldo_fiado is not None and saldo_fiado > total:
                        saldo_invalido = True
                    else:
                        saldo_fiado = total if es_fiado and saldo_fiado is None else saldo_fiado
                        venta = form.save(commit=False)
                        venta.creado_por = request.user
                        venta.total = total
                        venta.save()
                        for item in items:
                            producto = productos_actuales[item["producto"].pk]
                            cantidad = item["cantidad"]
                            ItemVenta.objects.create(
                                venta=venta, producto=producto, nombre_producto=producto.nombre,
                                cantidad=cantidad,
                                precio_unitario=producto.precio,
                            )
                            producto.stock -= cantidad
                            producto.save(update_fields=["stock"])
                        importe_cobrado = total - saldo_fiado if es_fiado else total
                        if importe_cobrado > 0 and es_fiado:
                            PagoFiado.objects.create(
                                venta=venta, importe=importe_cobrado,
                                metodo=form.cleaned_data["metodo_abono"],
                                creado_por=request.user,
                            )
                        if importe_cobrado > 0:
                            metodo_movimiento = (
                                form.cleaned_data["metodo_abono"] if es_fiado else venta.metodo
                            )
                            Movimiento.objects.create(
                                tipo=Movimiento.Tipo.ENTRADA, importe=importe_cobrado,
                                metodo=metodo_movimiento,
                                descripcion=f"Abono inicial venta #{venta.pk}" if es_fiado else f"Venta #{venta.pk}",
                                creado_por=request.user, venta=venta,
                            )
            if sin_stock:
                messages.error(request, "Stock insuficiente para: " + ", ".join(sin_stock))
            elif saldo_invalido:
                form.add_error("saldo_fiado", "Lo que queda debiendo no puede superar el total de la venta.")
            else:
                messages.success(request, f"Venta #{venta.pk} registrada por ${total:.2f}.")
                return redirect("ventas")
    return render(request, "caja/nueva_venta.html", {
        "form": form, "item_forms": item_forms,
    })


@login_required
def fiados(request):
    deudas = _fiados_abiertos().prefetch_related("pagos_fiado")
    return render(request, "caja/fiados.html", {
        "deudas": deudas,
        "saldo_pendiente": sum((venta.saldo_fiado for venta in deudas), Decimal("0.00")),
        "form": PagoFiadoForm(),
    })


@login_required
@require_POST
def pagar_fiado(request, pk):
    form = PagoFiadoForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Revisá el importe y el medio de pago del abono.")
        return redirect("fiados")
    with transaction.atomic():
        venta = get_object_or_404(
            Venta.objects.select_for_update().select_related("cliente"),
            pk=pk, metodo=Venta.Metodo.FIADO, anulada=False,
        )
        abonado = venta.pagos_fiado.aggregate(total=Sum("importe"))["total"] or Decimal("0.00")
        pendiente = venta.total - abonado
        pago = form.save(commit=False)
        if pago.importe > pendiente:
            messages.error(request, f"El abono supera el saldo pendiente de ${pendiente:.2f}.")
        else:
            pago.venta = venta
            pago.creado_por = request.user
            pago.save()
            Movimiento.objects.create(
                tipo=Movimiento.Tipo.ENTRADA,
                importe=pago.importe,
                metodo=pago.metodo,
                descripcion=f"Abono fiado #{venta.pk} · {venta.cliente.nombre}",
                creado_por=request.user,
                venta=venta,
            )
            messages.success(request, f"Abono de ${pago.importe:.2f} registrado.")
    return redirect("fiados")


@login_required
@require_POST
@requiere_permiso(PERM_ANULAR_VENTA, "ventas")
def anular_venta(request, pk):
    motivo = request.POST.get("motivo", "").strip()
    if not motivo or len(motivo) > 180:
        messages.error(request, "Ingresá un motivo válido (hasta 180 caracteres).")
        return redirect("ventas")
    with transaction.atomic():
        venta = get_object_or_404(Venta.objects.select_for_update().prefetch_related("items"), pk=pk)
        if venta.anulada:
            messages.info(request, "Esta venta ya estaba anulada.")
        elif venta.pagos_fiado.exists():
            messages.error(request, "No se puede anular un fiado con pagos registrados. Registrá primero la devolución del dinero.")
        else:
            for item in venta.items.all():
                producto = Producto.objects.select_for_update().get(pk=item.producto_id)
                producto.stock += item.cantidad
                producto.save(update_fields=["stock"])
            venta.anulada = True
            venta.motivo_anulacion = motivo
            venta.save(update_fields=["anulada", "motivo_anulacion"])
            venta.movimientos_caja.update(
                anulado=True, motivo_anulacion=motivo, anulado_por=request.user,
                fecha_anulacion=timezone.now(),
            )
            messages.success(request, "Venta anulada y stock restaurado.")
    return redirect("ventas")


def _clave_intentos(request, username):
    ip = request.META.get("REMOTE_ADDR", "")
    huella = hashlib.sha256(f"{username.lower()}|{ip}".encode()).hexdigest()
    return f"login-fallidos:{huella}"


def _destino_seguro(request):
    destino = request.POST.get("next") or request.GET.get("next") or ""
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        return destino
    return settings.LOGIN_REDIRECT_URL


@sensitive_post_parameters("password")
@csrf_protect
@never_cache
def login_view(request):
    if request.user.is_authenticated:
        return redirect(_destino_seguro(request))
    error = ""
    status = 200
    if request.method == "POST":
        username = request.POST.get("username", "").strip()[:150]
        password = request.POST.get("password", "")
        clave = _clave_intentos(request, username)
        if cache.get(clave, 0) >= settings.LOGIN_MAX_INTENTOS:
            error = "Demasiados intentos fallidos. Esperá unos minutos y volvé a intentar."
            status = 429
        else:
            user = authenticate(request, username=username, password=password)
            if user is not None and user.is_active:
                cache.delete(clave)
                login(request, user)
                return redirect(_destino_seguro(request))
            cache.add(clave, 0, settings.LOGIN_BLOQUEO_SEGUNDOS)
            try:
                intentos = cache.incr(clave)
            except ValueError:
                cache.set(clave, 1, settings.LOGIN_BLOQUEO_SEGUNDOS)
                intentos = 1
            if intentos >= settings.LOGIN_MAX_INTENTOS:
                logger.warning(
                    "Login bloqueado temporalmente para %r desde %s",
                    username, request.META.get("REMOTE_ADDR", "?"),
                )
            error = "Usuario o contraseña incorrectos."
    siguiente = request.POST.get("next") or request.GET.get("next") or ""
    if siguiente and _destino_seguro(request) != siguiente:
        siguiente = ""
    return render(
        request, "caja/login.html", {"error": error, "next": siguiente}, status=status,
    )


@require_POST
def logout_view(request):
    logout(request)
    return redirect("login")
