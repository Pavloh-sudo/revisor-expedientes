from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from expedientes.models import Cuenta


class Command(BaseCommand):
    help = "Crea una cuenta, o cambia su contraseña si ya existe. La contraseña se pide aquí."

    def add_arguments(self, parser):
        parser.add_argument("usuario")
        parser.add_argument("--nombre", default="", help="Con el que firma sus decisiones.")

    def handle(self, usuario, nombre, **_):
        cuenta = Cuenta.objects.filter(username=usuario).first() or Cuenta(username=usuario)
        cuenta.first_name = nombre or cuenta.first_name
        clave = getpass("Contraseña: ")
        if clave != getpass("Otra vez: "):
            raise CommandError("No son iguales.")
        try:
            validate_password(clave, cuenta)
        except ValidationError as e:
            raise CommandError(" ".join(e.messages)) from e
        cuenta.set_password(clave)
        cuenta.save()
        self.stdout.write(f"Lista la cuenta {usuario}.")
