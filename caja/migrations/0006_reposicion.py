import decimal

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ("caja", "0005_remove_card_and_other_payment_methods"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Reposicion",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID",
                    ),
                ),
                (
                    "cantidad_utilizada",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=10,
                        validators=[django.core.validators.MinValueValidator(decimal.Decimal("0.01"))],
                    ),
                ),
                (
                    "cantidad_producida",
                    models.DecimalField(
                        decimal_places=2,
                        max_digits=10,
                        validators=[django.core.validators.MinValueValidator(decimal.Decimal("0.01"))],
                    ),
                ),
                ("fecha", models.DateTimeField(default=django.utils.timezone.now)),
                (
                    "creado_por",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "producto_destino",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reposiciones_destino",
                        to="caja.producto",
                    ),
                ),
                (
                    "producto_origen",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reposiciones_origen",
                        to="caja.producto",
                    ),
                ),
            ],
            options={
                "ordering": ["-fecha", "-id"],
            },
        ),
        migrations.AddConstraint(
            model_name="reposicion",
            constraint=models.CheckConstraint(
                condition=~models.Q(producto_origen=models.F("producto_destino")),
                name="reposicion_productos_distintos",
            ),
        ),
        migrations.AddConstraint(
            model_name="reposicion",
            constraint=models.CheckConstraint(
                condition=models.Q(cantidad_utilizada__gt=0),
                name="reposicion_cantidad_utilizada_positiva",
            ),
        ),
        migrations.AddConstraint(
            model_name="reposicion",
            constraint=models.CheckConstraint(
                condition=models.Q(cantidad_producida__gt=0),
                name="reposicion_cantidad_producida_positiva",
            ),
        ),
    ]
