"""Permisos para acciones sensibles de la caja.

Cualquier usuario con sesión puede vender, cobrar fiados, registrar
movimientos, clientes, productos y reposiciones. Las acciones que permiten
borrar rastros, mover dinero o cambiar precios/stock a mano requieren un
permiso explícito. Los superusuarios los tienen todos; para un empleado de
confianza, agregalo al grupo "Encargados" (comando `asignar_encargado` o
desde el panel de administración).
"""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.models import Group, Permission
from django.shortcuts import redirect

GRUPO_ENCARGADOS = "Encargados"

PERM_ANULAR_VENTA = "caja.change_venta"
PERM_ANULAR_MOVIMIENTO = "caja.change_movimiento"
PERM_RETIRO_MENSUAL = "caja.add_retiromensual"
PERM_EDITAR_PRODUCTO = "caja.change_producto"
PERM_AJUSTAR_STOCK = "caja.add_ajustestock"

PERMISOS_ENCARGADO = (
    PERM_ANULAR_VENTA,
    PERM_ANULAR_MOVIMIENTO,
    PERM_RETIRO_MENSUAL,
    PERM_EDITAR_PRODUCTO,
    PERM_AJUSTAR_STOCK,
)


def asegurar_grupo_encargados():
    """Crea (o completa) el grupo Encargados con los permisos sensibles."""
    grupo, _ = Group.objects.get_or_create(name=GRUPO_ENCARGADOS)
    permisos = []
    for nombre in PERMISOS_ENCARGADO:
        app_label, codename = nombre.split(".")
        permisos.append(
            Permission.objects.get(content_type__app_label=app_label, codename=codename)
        )
    grupo.permissions.add(*permisos)
    return grupo


def requiere_permiso(permiso, volver_a):
    """Como permission_required, pero avisa con un mensaje en vez de un 403 seco."""
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            if not request.user.has_perm(permiso):
                messages.error(
                    request,
                    "No tenés permiso para esta acción. Pedíselo a un encargado.",
                )
                return redirect(volver_a)
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador
