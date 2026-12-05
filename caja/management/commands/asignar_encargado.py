from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from caja.permisos import asegurar_grupo_encargados


class Command(BaseCommand):
    help = (
        "Agrega (o quita con --quitar) un usuario al grupo Encargados, que puede "
        "anular ventas y movimientos, confirmar el retiro mensual, editar "
        "productos y ajustar stock."
    )

    def add_arguments(self, parser):
        parser.add_argument("usuario")
        parser.add_argument("--quitar", action="store_true", help="Quitar al usuario del grupo.")

    def handle(self, *args, usuario, quitar, **options):
        user_model = get_user_model()
        try:
            user = user_model._default_manager.get(**{user_model.USERNAME_FIELD: usuario})
        except user_model.DoesNotExist as error:
            raise CommandError(f"No existe el usuario {usuario}.") from error
        grupo = asegurar_grupo_encargados()
        if quitar:
            user.groups.remove(grupo)
            self.stdout.write(self.style.SUCCESS(f"{usuario} ya no es encargado."))
        else:
            user.groups.add(grupo)
            self.stdout.write(self.style.SUCCESS(f"{usuario} ahora es encargado."))
