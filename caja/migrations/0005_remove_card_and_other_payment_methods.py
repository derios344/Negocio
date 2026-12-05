from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("caja", "0004_alter_venta_metodo_pagofiado"),
    ]

    operations = [
        migrations.AlterField(
            model_name="venta",
            name="metodo",
            field=models.CharField(
                choices=[
                    ("EFECTIVO", "Efectivo"),
                    ("TRANSFERENCIA", "Transferencia"),
                    ("FIADO", "Fiado"),
                ],
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="pagofiado",
            name="metodo",
            field=models.CharField(
                choices=[
                    ("EFECTIVO", "Efectivo"),
                    ("TRANSFERENCIA", "Transferencia"),
                ],
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="movimiento",
            name="metodo",
            field=models.CharField(
                choices=[
                    ("EFECTIVO", "Efectivo"),
                    ("TRANSFERENCIA", "Transferencia"),
                ],
                max_length=20,
                verbose_name="medio de pago",
            ),
        ),
    ]
