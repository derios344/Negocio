"""Configuración de Django.

Los valores sensibles y los de producción se leen de variables de entorno.
Por defecto (sin variables) la configuración es SEGURA: DEBUG desactivado,
hosts limitados al propio equipo y HTTPS obligatorio. `manage.py` activa
DEBUG solo para uso local (runserver, tests, migraciones) si no se define
DJANGO_DEBUG; el servidor de producción (wsgi/asgi) no lo hace.
"""
from pathlib import Path
import os
import secrets

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(nombre, default=False):
    valor = os.environ.get(nombre)
    if valor is None or valor.strip() == "":
        return default
    return valor.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


def _env_list(nombre):
    return [v.strip() for v in os.environ.get(nombre, "").split(",") if v.strip()]


def _env_int(nombre, default):
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        return default
    try:
        return int(valor)
    except ValueError as error:
        raise ImproperlyConfigured(f"{nombre} debe ser un número entero.") from error


DEBUG = _env_bool("DJANGO_DEBUG", False)

# --- Clave secreta -----------------------------------------------------------
# Prioridad: variable de entorno > archivo local .secret_key (se genera solo,
# está en .gitignore). Nunca se usa una clave escrita en el código.
_CLAVES_INSEGURAS = {"solo-para-demo-cambiar-antes-de-publicar-8d4f3b5a2c1e"}
SECRET_KEY_FILE = Path(os.environ.get("DJANGO_SECRET_KEY_FILE", BASE_DIR / ".secret_key"))


def _leer_o_crear_clave(ruta):
    if ruta.exists():
        clave = ruta.read_text(encoding="utf-8").strip()
        if clave:
            return clave
    clave = secrets.token_urlsafe(50)
    ruta.write_text(clave, encoding="utf-8")
    try:
        os.chmod(ruta, 0o600)
    except OSError:  # Windows o sistemas sin permisos POSIX
        pass
    return clave


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip() or _leer_o_crear_clave(SECRET_KEY_FILE)
if (
    SECRET_KEY in _CLAVES_INSEGURAS
    or SECRET_KEY.startswith("django-insecure-")
    or len(SECRET_KEY) < 50
    or len(set(SECRET_KEY)) < 5
):
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY es insegura: usá una clave aleatoria de 50+ caracteres."
    )

# --- Hosts -------------------------------------------------------------------
# Con DEBUG (uso local en la LAN) se acepta cualquier host. Sin DEBUG solo los
# indicados en DJANGO_ALLOWED_HOSTS (o el propio equipo si no se definió).
ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS") or (
    ["*"] if DEBUG else ["localhost", "127.0.0.1", "[::1]"]
)
CSRF_TRUSTED_ORIGINS = _env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "caja",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(os.environ.get("DJANGO_DB_PATH", BASE_DIR / "db.sqlite3")),
        "OPTIONS": {"timeout": 20},
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Cordoba"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = Path(os.environ.get("DJANGO_STATIC_ROOT", BASE_DIR / "staticfiles"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"

# Ruta del panel de administración (cambiarla reduce ataques automatizados).
ADMIN_URL = os.environ.get("DJANGO_ADMIN_URL", "admin/").strip("/") + "/"

# Bloqueo de inicio de sesión tras intentos fallidos (por usuario + IP).
LOGIN_MAX_INTENTOS = _env_int("DJANGO_LOGIN_MAX_INTENTOS", 5)
LOGIN_BLOQUEO_SEGUNDOS = _env_int("DJANGO_LOGIN_BLOQUEO_SEGUNDOS", 15 * 60)

# --- Cookies, sesión y cabeceras --------------------------------------------
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = _env_int("DJANGO_SESSION_SECONDS", 12 * 60 * 60)
CSRF_COOKIE_HTTPONLY = True  # ningún JS de la app lee la cookie CSRF
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

# --- HTTPS (activo por defecto cuando DEBUG está apagado) -------------------
SECURE_SSL_REDIRECT = _env_bool("DJANGO_SECURE_SSL_REDIRECT", not DEBUG)
SESSION_COOKIE_SECURE = _env_bool("DJANGO_SECURE_COOKIES", not DEBUG)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_HSTS_SECONDS = _env_int("DJANGO_SECURE_HSTS_SECONDS", 0 if DEBUG else 3600)
SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = _env_bool("DJANGO_SECURE_HSTS_PRELOAD", False)
# Solo activar si un proxy (nginx, Caddy, etc.) termina HTTPS y SIEMPRE
# reemplaza la cabecera X-Forwarded-Proto. Si no, un atacante podría falsearla.
if _env_bool("DJANGO_BEHIND_HTTPS_PROXY", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "ERROR"},
        "django.security": {"handlers": ["console"], "level": "WARNING"},
        "caja.seguridad": {"handlers": ["console"], "level": "WARNING"},
    },
}
