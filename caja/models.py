from decimal import Decimal, ROUND_HALF_UP
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone


class Producto(models.Model):
    nombre = models.CharField(max_length=120)
    codigo = models.CharField(max_length=40, blank=True, null=True, unique=True)
    precio = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    stock = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    stock_minimo = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Cliente(models.Model):
    nombre = models.CharField(max_length=120)
    telefono = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    creado = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Venta(models.Model):
    class Metodo(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"
        FIADO = "FIADO", "Fiado"

    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    cliente = models.ForeignKey(Cliente, null=True, blank=True, on_delete=models.PROTECT, related_name="ventas")
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="ventas")
    metodo = models.CharField(max_length=20, choices=Metodo.choices)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    anulada = models.BooleanField(default=False)
    motivo_anulacion = models.CharField(max_length=180, blank=True)

    class Meta:
        ordering = ["-fecha", "-id"]

    def __str__(self):
        return f"Venta #{self.pk}"

    @property
    def saldo_fiado(self):
        importe_pagado = getattr(self, "importe_pagado", None)
        if importe_pagado is None:
            importe_pagado = self.pagos_fiado.aggregate(total=Sum("importe"))["total"] or Decimal("0.00")
        return self.total - importe_pagado


class ItemVenta(models.Model):
    venta = models.ForeignKey(Venta, on_delete=models.PROTECT, related_name="items")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="items_venta")
    nombre_producto = models.CharField(max_length=120, blank=True, default="")
    cantidad = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    precio_unitario = models.DecimalField(max_digits=12, decimal_places=2)

    @property
    def subtotal(self):
        return (self.cantidad * self.precio_unitario).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class PagoFiado(models.Model):
    class Metodo(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"

    venta = models.ForeignKey(Venta, on_delete=models.PROTECT, related_name="pagos_fiado")
    importe = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    metodo = models.CharField(max_length=20, choices=Metodo.choices)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-fecha", "-id"]


class AjusteStock(models.Model):
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="ajustes")
    cantidad = models.DecimalField(max_digits=10, decimal_places=2)
    motivo = models.CharField(max_length=180)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-fecha", "-id"]


class Reposicion(models.Model):
    producto_origen = models.ForeignKey(
        Producto, on_delete=models.PROTECT, related_name="reposiciones_origen"
    )
    cantidad_utilizada = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    producto_destino = models.ForeignKey(
        Producto, on_delete=models.PROTECT, related_name="reposiciones_destino"
    )
    cantidad_producida = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    producto_destino_2 = models.ForeignKey(
        Producto, null=True, blank=True, on_delete=models.PROTECT,
        related_name="reposiciones_destino_secundario",
    )
    cantidad_producida_2 = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-fecha", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(producto_origen=models.F("producto_destino")),
                name="reposicion_productos_distintos",
            ),
            models.CheckConstraint(
                condition=models.Q(cantidad_utilizada__gt=0),
                name="reposicion_cantidad_utilizada_positiva",
            ),
            models.CheckConstraint(
                condition=models.Q(cantidad_producida__gt=0),
                name="reposicion_cantidad_producida_positiva",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(producto_destino_2__isnull=True, cantidad_producida_2__isnull=True)
                    | models.Q(producto_destino_2__isnull=False, cantidad_producida_2__gt=0)
                ),
                name="reposicion_destino_secundario_completo",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(producto_destino_2__isnull=True)
                    | ~models.Q(producto_origen=models.F("producto_destino_2"))
                ),
                name="reposicion_origen_distinto_destino_2",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(producto_destino_2__isnull=True)
                    | ~models.Q(producto_destino=models.F("producto_destino_2"))
                ),
                name="reposicion_destinos_distintos",
            ),
        ]

    def __str__(self):
        return f"{self.producto_origen} → {self.producto_destino}"


class Movimiento(models.Model):
    class Tipo(models.TextChoices):
        ENTRADA = "ENTRADA", "Entrada"
        SALIDA = "SALIDA", "Salida"

    class Metodo(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"

    tipo = models.CharField("tipo", max_length=10, choices=Tipo.choices)
    importe = models.DecimalField(
        "importe", max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )
    metodo = models.CharField("medio de pago", max_length=20, choices=Metodo.choices)
    descripcion = models.CharField("descripción", max_length=180, blank=True)
    fecha = models.DateTimeField("fecha", default=timezone.now, db_index=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="movimientos", verbose_name="registrado por"
    )
    anulado = models.BooleanField(default=False)
    motivo_anulacion = models.CharField(max_length=180, blank=True)
    anulado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.PROTECT, related_name="movimientos_anulados"
    )
    fecha_anulacion = models.DateTimeField(null=True, blank=True)
    venta = models.ForeignKey(Venta, null=True, blank=True, on_delete=models.PROTECT, related_name="movimientos_caja")

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "movimiento"
        verbose_name_plural = "movimientos"
        indexes = [
            models.Index(fields=["tipo", "fecha"]),
            models.Index(fields=["metodo", "fecha"]),
            models.Index(fields=["anulado", "fecha"]),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} ${self.importe} ({self.get_metodo_display()})"


class RetiroMensual(models.Model):
    periodo = models.DateField("período", unique=True)
    saldo_base = models.DecimalField(
        "saldo usado para el cálculo", max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    importe = models.DecimalField(
        "importe retirado", max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    movimiento = models.OneToOneField(
        Movimiento, on_delete=models.PROTECT, related_name="retiro_mensual",
    )

    class Meta:
        ordering = ["-periodo"]
        verbose_name = "retiro mensual"
        verbose_name_plural = "retiros mensuales"

    def __str__(self):
        return f"{self.periodo:%m/%Y} · ${self.importe}"
