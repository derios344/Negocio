from getpass import getpass

from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.password_validation import (
    NumericPasswordValidator,
    get_default_password_validators,
)
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from caja.permisos import asegurar_grupo_encargados


class Command(BaseCommand):
    help = (
        "Crea un usuario normal sin permisos de administración. Con --encargado "
        "se agrega al grupo Encargados (anulaciones, retiro, precios y stock)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--encargado", action="store_true",
            help="Agregar el usuario al grupo Encargados.",
        )

    def handle(self, *args, **options):
        user_model = get_user_model()
        username_field = user_model.USERNAME_FIELD
        username = input("Nombre de usuario: ").strip()
        if not username:
            raise CommandError("El nombre de usuario no puede estar vacío.")

        try:
            username = user_model._meta.get_field(username_field).clean(username, None)
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error

        if user_model._default_manager.filter(**{username_field: username}).exists():
            raise CommandError("Ya existe un usuario con ese nombre.")

        email = input("Correo electrónico (opcional): ").strip()
        user = user_model(**{username_field: username}, email=email)
        password = getpass("Contraseña: ")
        if password != getpass("Repetí la contraseña: "):
            raise CommandError("Las contraseñas no coinciden.")

        try:
            validators = [
                validator
                for validator in get_default_password_validators()
                if not isinstance(validator, NumericPasswordValidator)
            ]
            password_validation.validate_password(
                password, user=user, password_validators=validators
            )
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error

        nuevo = user_model._default_manager.create_user(
            **{username_field: username},
            email=email,
            password=password,
        )
        if options.get("encargado"):
            nuevo.groups.add(asegurar_grupo_encargados())
        self.stdout.write(self.style.SUCCESS(f"Usuario {username} creado correctamente."))
