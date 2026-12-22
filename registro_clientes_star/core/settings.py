from pathlib import Path
from decouple import config, Csv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.0/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = config('SECRET_KEY')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = config('DEBUG', default=False, cast=bool)

ALLOWED_HOSTS = config('ALLOWED_HOSTS', default=[], cast=Csv())


# ======================================================
# SEGURIDAD
# ======================================================
# Claves anteriores aceptadas mientras se rota SECRET_KEY: las
# sesiones abiertas siguen válidas. Ver .env.example.
SECRET_KEY_FALLBACKS = config('SECRET_KEY_FALLBACKS', default='', cast=Csv())

# Dominios desde los que se envían formularios (con esquema),
# p. ej. https://gestionagua.pythonanywhere.com
CSRF_TRUSTED_ORIGINS = config('CSRF_TRUSTED_ORIGINS', default='', cast=Csv())

# Sesión: se cierra tras 8 horas sin uso (una jornada laboral).
SESSION_COOKIE_AGE = config('SESSION_COOKIE_AGE', default=60 * 60 * 8, cast=int)
SESSION_SAVE_EVERY_REQUEST = True

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'SAMEORIGIN'  # el admin abre ventanas emergentes propias

if not DEBUG:
    # Producción: todo por HTTPS. PythonAnywhere termina el TLS en su
    # proxy y avisa el esquema original con X-Forwarded-Proto.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=True, cast=bool)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # HSTS: empezar con poco tiempo y subirlo (p. ej. 31536000)
    # cuando se confirme que todo funciona por HTTPS.
    SECURE_HSTS_SECONDS = config('SECURE_HSTS_SECONDS', default=3600, cast=int)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False

# Avisos de "check --deploy" que se aceptan a propósito:
#  - W005/W021: HSTS sin subdominios ni preload, porque el sitio vive en un
#    subdominio compartido (pythonanywhere.com) que no controlamos.
#  - W019: X-Frame-Options SAMEORIGIN en lugar de DENY, para las ventanas
#    emergentes del propio admin.
SILENCED_SYSTEM_CHECKS = ['security.W005', 'security.W021', 'security.W019']
AUTH_USER_MODEL = "usuarios.Usuario"

# Application definition

INSTALLED_APPS = [
    # Tema del admin: debe ir antes de django.contrib.admin
    'unfold',
    'unfold.contrib.filters',
    'unfold.contrib.forms',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'apps.common',
    'apps.cuenta_cliente',
    'apps.dispositivo',
    'apps.facturacion',
    'apps.proyecto',
    'apps.servicio',
    'apps.sistema',
    'apps.usuarios',
    'apps.telecom',
    'apps.remito',
    'apps.instalacion',
    'apps.orden_trabajo',
    'apps.catalogo',
    # Frontend para el trabajo diario (fuera del admin).
    'apps.portal',
    'apps.perfil',
    'apps.notificaciones',

]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.notificaciones.context_processors.notificaciones',
                'apps.portal.context_processors.estaticos',
            ],
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'
ASGI_APPLICATION = 'core.asgi.application'

# Database
# https://docs.djangoproject.com/en/6.0/ref/settings/#databases

# DATABASES = {
#     'default': {
#         'ENGINE': 'django.db.backends.sqlite3',
#         'NAME': BASE_DIR / 'db.sqlite3',
#     }
# }
# Database
# https://docs.djangoproject.com/en/5.1/ref/settings/#databases
DATABASES = {
    "default":
        {
            "ENGINE": 'django.db.backends.mysql',
            "NAME": config('DB_NAME'),
            "USER": config('DB_USER'),
            "PASSWORD": config('DB_PASSWORD'),
            "HOST": config('DB_HOST'),
            "PORT": config('DB_PORT'),
            "OPTIONS": {
                "charset": "utf8mb4",
            },
        }
}


# Tests: por defecto en SQLite en memoria (rápidos y sin pedir
# permisos de MySQL; así corren también en GitHub Actions).
# Con TEST_DB=mysql usan una base test_<DB_NAME>, para lo cual el
# usuario de MySQL necesita permiso para crearla.
import sys  # noqa: E402

if 'test' in sys.argv[1:2] and config('TEST_DB', default='sqlite') == 'sqlite':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        }
    }
    # Hashing rápido para crear usuarios en los tests.
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

# Los tests usan el cliente HTTP de Django (sin HTTPS): sin esto,
# con DEBUG=False (como en GitHub Actions) todo responde 301.
if 'test' in sys.argv[1:2]:
    SECURE_SSL_REDIRECT = False


# Password validation
# https://docs.djangoproject.com/en/6.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 10},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.0/topics/i18n/

LANGUAGE_CODE = 'es-ar'

TIME_ZONE = 'America/Argentina/Buenos_Aires'

USE_I18N = True

# Traducciones propias (incluye los textos de django-unfold)
LOCALE_PATHS = [BASE_DIR / 'locale']

USE_TZ = True


# Mail y notificaciones
# Sin configurar, los mails se escriben en la consola y no se manda nada.
EMAIL_BACKEND = config('EMAIL_BACKEND', default='django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = config('EMAIL_HOST', default='localhost')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)
EMAIL_USE_SSL = config('EMAIL_USE_SSL', default=False, cast=bool)
EMAIL_TIMEOUT = config('EMAIL_TIMEOUT', default=10, cast=int)
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default='Star <no-responder@localhost>')
# Si es True, cada notificación del portal también se manda por mail.
NOTIFICACIONES_POR_MAIL = config('NOTIFICACIONES_POR_MAIL', default=False, cast=bool)
# Dirección pública del portal, para los enlaces de los mails.
SITE_URL = config('SITE_URL', default='')

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.0/howto/static-files/

STATIC_URL = 'static/'
if DEBUG:
    STATICFILES_DIRS = BASE_DIR / 'static',
else:
    STATIC_ROOT = BASE_DIR / 'static'


MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Login propio del portal (/login/). El admin conserva el suyo
# (/admin/login/) y vuelve a /admin/ después de ingresar.
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'portal:inicio'



# ======================================================
# GOOGLE DRIVE
# ======================================================

GOOGLE_DRIVE_CLIENT_SECRETS_FILE = (
    BASE_DIR
    / ".secrets"
    / "google_drive_client_secret.json"
)

GOOGLE_DRIVE_TOKEN_FILE = (
    BASE_DIR
    / ".secrets"
    / "google_drive_token.json"
)

GOOGLE_DRIVE_SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
]

GOOGLE_DRIVE_ROOT_FOLDER_NAME = (
    "REGISTRO CLIENTES STAR"
)


# ======================================================
# CIFRADO DE CAMPOS SENSIBLES
# ======================================================
# Clave Fernet opcional (si falta, se deriva de SECRET_KEY).
# Generar con:  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

FIELD_ENCRYPTION_KEY = config('FIELD_ENCRYPTION_KEY', default='')


# ======================================================
# DATOS DE LA EMPRESA (presupuestos en PDF)
# ======================================================
# Se imprimen en el encabezado y el pie del modelo institucional
# 0000_PRESUPUESTO. El membrete (logos e ISO) y el logo del pie
# son imágenes en apps/common/static/common/img/.
# Las aclaraciones comerciales se administran en el admin.

EMPRESA = {
    'nombre_comercial': config('EMPRESA_NOMBRE_COMERCIAL', default='Star Servicios Empresarios'),
    'razon_social': config('EMPRESA_RAZON_SOCIAL', default='STAR Servicios Empresarios S.A.'),
    'direccion_corta': config(
        'EMPRESA_DIRECCION_CORTA', default='Av. Sarmiento 1301 – Resistencia – Chaco',
    ),
    'direccion': config(
        'EMPRESA_DIRECCION', default='Casa Central – Av. Sarmiento 1301 – Resistencia Chaco',
    ),
    'telefono': config('EMPRESA_TELEFONO', default='Tel. 0810 555 7827'),
    'web': config('EMPRESA_WEB', default='www.starsa.com.ar'),
    'cuit': config('EMPRESA_CUIT', default='30-66971340-8'),
    'convenio_multilateral': config('EMPRESA_CONVENIO_MULTILATERAL', default='30-66971340-8'),
    'inicio_actividad': config('EMPRESA_INICIO_ACTIVIDAD', default='01/11/95'),
}

# Carpeta con segoeui.ttf / seguisb.ttf para los PDF (opcional:
# en Windows se toman del sistema; si no hay, Calibri, Carlito o Helvetica).
PRESUPUESTO_FUENTES_DIR = config('PRESUPUESTO_FUENTES_DIR', default='')

# Remito de los presupuestos Telecom: punto de venta y primer
# número de la serie (para continuar una numeración existente).
TELECOM_REMITO_PUNTO_VENTA = config('TELECOM_REMITO_PUNTO_VENTA', default=1, cast=int)
TELECOM_REMITO_NUMERO_INICIAL = config('TELECOM_REMITO_NUMERO_INICIAL', default=1, cast=int)

# Remitos de entrega (apps/remito). Apagada: el único que genera
# remitos es el presupuesto Telecom (ver apps/remito/habilitacion.py).
REMITO_APP_HABILITADA = config('REMITO_APP_HABILITADA', default=False, cast=bool)
# Usan otro punto de venta que el
# PDF de Telecom, para que no haya dos remitos con el mismo número.
REMITO_PUNTO_VENTA = config('REMITO_PUNTO_VENTA', default=2, cast=int)
REMITO_NUMERO_INICIAL = config('REMITO_NUMERO_INICIAL', default=1, cast=int)


# ======================================================
# REGISTRO DE ERRORES
# ======================================================
# Los errores y avisos van a la consola (en PythonAnywhere
# quedan en el "error log" del sitio).

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {'format': '[{asctime}] {levelname} {name}: {message}', 'style': '{'},
    },
    'handlers': {
        'consola': {'class': 'logging.StreamHandler', 'formatter': 'simple'},
    },
    'root': {'handlers': ['consola'], 'level': 'WARNING'},
    'loggers': {
        # Reemplaza el manejador propio de Django para no duplicar
        # cada mensaje (el suyo y el de 'root').
        'django': {'handlers': ['consola'], 'level': 'INFO', 'propagate': False},
        'django.security': {'handlers': ['consola'], 'level': 'WARNING', 'propagate': False},
    },
}


# ======================================================
# TEMA DEL ADMIN (django-unfold)
# ======================================================

from core.admin_theme import UNFOLD  # noqa: E402,F401