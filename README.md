# Negocio

Sistema comercial liviano para ventas, productos, inventario, clientes y caja. Está construido con Django y SQLite, con una interfaz adaptable a teléfonos y computadoras y sin dependencias de CDN para mostrar las pantallas.

## Requisitos e instalación

Requiere Python 3.12 o posterior.

```bash
cd ~/pruebas/Negocio/Negocio
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py check
```

Al instalar una actualización, ejecutá `python manage.py migrate` para aplicar los cambios de base de datos.

En Windows, ejecutá `crear_usuario_windows.bat` para crear un usuario normal. El archivo solicita nombre, correo opcional y contraseña; el usuario creado no tiene permisos de administración. También podés usarlo luego de la instalación para dar acceso a otra persona.

## Iniciar en la red local

En el equipo que funcionará como servidor:

```bash
source .venv/bin/activate
python manage.py runserver 0.0.0.0:8000
```

Consultá la IP privada del equipo con `hostname -I`. Desde otro dispositivo conectado a la misma red, abrí `http://IP-DEL-EQUIPO:8000/` e iniciá sesión con el usuario creado. En modo de desarrollo Django acepta la dirección local de la red; para limitar hosts, definí `DJANGO_ALLOWED_HOSTS` con una lista separada por comas.

Permití el puerto 8000 en el firewall únicamente para la red local si hace falta. No publiques el servidor de desarrollo en Internet ni configures reenvío de puertos en el router.

## Funciones

- Registro de ventas con varios productos, cliente opcional y pago en efectivo o transferencia; también permite registrar ventas fiadas.
- Validación de stock disponible y descuento automático al confirmar la venta.
- Anulación de ventas con motivo, restauración de stock y conservación del registro.
- Catálogo de productos, precios, stock mínimo y ajustes auditables para agregar o quitar existencias.
- Reposición/producción: elegí y buscá un producto de origen, la cantidad que se utiliza y uno o dos productos elaborados con sus cantidades; se validan y actualizan los stocks y queda un historial auditable.
- Gráficas locales de ventas diarias, entradas y salidas de caja de los últimos 7 días y existencias de productos activos; no dependen de servicios externos.
- Clientes e historial de ventas recientes.
- Caja diaria con entradas y salidas, resumen por medio de pago y conciliación orientativa de efectivo.
- Balance acumulado de caja desde cero, ventas brutas de la semana y el mes, y saldo pendiente de fiados.
- Retiro mensual del 8% del saldo disponible, confirmable desde el día 11; queda registrado como salida y con su saldo base en el historial.
- Cuenta de fiado por cliente con abonos parciales; al registrar una venta fiada se puede indicar cuánto queda debiendo y el sistema registra como cobrado el resto.
- Acceso protegido mediante usuarios de Django; administración disponible en `/admin/`.

## Alcance y operación segura

Esta versión no incluye facturación electrónica ARCA/AFIP, compras a proveedores, múltiples cajas/sucursales ni cierres de caja persistentes. El registro de pagos solo identifica el medio elegido: no procesa pagos electrónicos ni se conecta a Mercado Pago. El balance de caja parte de cero; el importe de ventas fiadas se muestra aparte hasta que se registran abonos. Las ventas fiadas que ya tienen abonos no se pueden anular desde la interfaz.

SQLite y `runserver` son apropiados para una prueba o un uso interno pequeño en una red confiable, pero no reemplazan una instalación de producción. No guardes datos de pago sensibles en esta aplicación.

## Permisos

Cualquier usuario con sesión puede vender, cobrar fiados, registrar movimientos, clientes, productos y reposiciones. Estas acciones requieren ser **encargado** (o superusuario):

- Anular ventas y movimientos.
- Confirmar el retiro mensual.
- Editar productos (precios) y ajustar stock.

Para dar ese rol: `python manage.py asignar_encargado NOMBRE` (o `--quitar` para sacarlo), `crear_encargado_windows.bat` para crear uno nuevo, o desde `/admin/` → Grupos → "Encargados". En el panel de administración, ventas, movimientos, pagos, ajustes y reposiciones son de solo lectura y el stock no se edita a mano.

Tras 5 intentos fallidos de inicio de sesión para un mismo usuario desde la misma IP, se bloquea 15 minutos.

## Configuración y publicación

Sin variables de entorno, la configuración es segura por defecto: `DEBUG` apagado, hosts limitados al propio equipo y HTTPS obligatorio. `manage.py` (runserver, tests, migrate) activa `DEBUG` solo si no definiste `DJANGO_DEBUG`, así el uso local en la red sigue igual. El servidor de producción (gunicorn/uwsgi/waitress apuntando a `config.wsgi`) no lo activa.

La clave secreta se toma de `DJANGO_SECRET_KEY`; si no existe, se genera una al azar en `.secret_key` (no lo subas a git ni lo compartas).

Variables para producción:

| Variable | Ejemplo | Obligatoria |
|---|---|---|
| `DJANGO_DEBUG` | `0` | Sí (también al usar `manage.py`) |
| `DJANGO_SECRET_KEY` | 50+ caracteres aleatorios | Recomendada |
| `DJANGO_ALLOWED_HOSTS` | `negocio.ejemplo.com` | Sí |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://negocio.ejemplo.com` | Sí si hay proxy |
| `DJANGO_BEHIND_HTTPS_PROXY` | `1` solo si nginx/Caddy termina HTTPS y fija `X-Forwarded-Proto` | Según instalación |
| `DJANGO_SECURE_HSTS_SECONDS` | `31536000` (tras verificar HTTPS; por defecto 3600) | No |
| `DJANGO_ADMIN_URL` | `gestion-interna-7f3/` | No |
| `DJANGO_SESSION_SECONDS` | `43200` (12 h por defecto) | No |

Generar una clave: `python -c "import secrets; print(secrets.token_urlsafe(50))"`.

Antes de publicar: `DJANGO_DEBUG=0 python manage.py check --deploy`, `python manage.py collectstatic`, servir `staticfiles/` desde el servidor web, backups automatizados y pruebas de restauración.

### Despliegue en Railway

El proyecto incluye un `Procfile` para iniciar en Railway. El proceso ejecuta las migraciones, recopila los archivos estáticos y arranca Gunicorn en el puerto asignado por la plataforma. WhiteNoise sirve los archivos estáticos recolectados.

En Railway, agregá una base PostgreSQL al proyecto y asegurate de que su variable `DATABASE_URL` esté disponible para el servicio web (Railway puede ofrecerla como referencia, por ejemplo `${{Postgres.DATABASE_URL}}`). No uses el `db.sqlite3` del contenedor como almacenamiento de producción: el sistema de archivos del servicio puede ser efímero y perder datos durante despliegues o reinicios. SQLite se conserva como opción local.

Configurá estas variables en **Service → Variables**:

| Variable | Valor |
|---|---|
| `DJANGO_DEBUG` | `0` |
| `DJANGO_SECRET_KEY` | Clave aleatoria generada con `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DATABASE_URL` | URL de conexión de PostgreSQL de Railway |
| `RAILWAY_PUBLIC_DOMAIN` | Dominio público asignado al servicio, por ejemplo `negocio-production-b3648808.up.railway.app` |

Con `RAILWAY_PUBLIC_DOMAIN`, Django agrega el host permitido y el origen CSRF HTTPS de Railway, y confía en el encabezado HTTPS de su proxy. No es necesario activar manualmente `DJANGO_BEHIND_HTTPS_PROXY` para ese dominio. Si el entorno no expone automáticamente `RAILWAY_PUBLIC_DOMAIN`, definilo con el hostname público sin `https://`.

Después del primer despliegue, creá el usuario encargado desde la consola del servicio con `python manage.py crear_usuario --encargado` o `python manage.py createsuperuser`. No compartas la URL de PostgreSQL ni la clave secreta. Verificá el arranque, el acceso HTTPS, los archivos CSS, una migración y el acceso a la base persistente antes de cargar datos reales.
