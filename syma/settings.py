import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv
import dj_database_url

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

GOOGLE_CREDENTIALS_FILE = os.path.join(BASE_DIR, "credentials.json")

# Carpeta raíz de Drive con el archivo de personal («Cargos»): <raíz>/<año>/<mes>/<archivo con 1Q o 2Q en el nombre>.
# En local se puede apuntar a una copia de prueba con DRIVE_CARGOS_FOLDER_ID en el .env.
DRIVE_CARGOS_FOLDER_ID = os.environ.get("DRIVE_CARGOS_FOLDER_ID", "1aN_dq95lckVrCo6NWMMqjRinV3XTkOCP")

if os.path.exists(GOOGLE_CREDENTIALS_FILE):
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = GOOGLE_CREDENTIALS_FILE

SECRET_KEY = os.environ.get('SECRET_KEY')

DEBUG = os.environ.get('DEBUG', 'False') == 'True'

ALLOWED_HOSTS = [
    'syma-pro-527664656835.us-central1.run.app',
    'coral-app-g5qh8.ondigitalocean.app',
    'syma-pro.me',
    'www.syma-pro.me',
    'localhost',
    '127.0.0.1'
]

# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'widget_tweaks',
    'django.contrib.sites',
    'django.contrib.humanize',
    'anymail',
    'django_apscheduler',
    'storages',
    'core',
    'personal',
    'usuario',
    'medicion_rendimiento',
    'proyectos',
    'bitacora',
    'registro_asistencia',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # Todo el sitio exige sesión; solo se salta con @login_not_required (login, recuperar contraseña, cron con token)
    'django.contrib.auth.middleware.LoginRequiredMiddleware',
    # Quien debe cambiar su contraseña no puede usar el resto del sitio hasta hacerlo
    'usuario.middleware.CambioPasswordObligatorioMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'syma.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / "templates"],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                "django.template.context_processors.debug",
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'syma.wsgi.application'

database_url = os.environ.get('DATABASE_URL')

if database_url:
    db_config = dj_database_url.config(
        default=database_url,
        conn_max_age=0,
        ssl_require=not database_url.startswith('sqlite')
    )
    
    # El modo SSL solo aplica a MySQL (así se puede probar en local con DATABASE_URL=sqlite:///...)
    if db_config.get('ENGINE', '').endswith('mysql') and 'OPTIONS' in db_config:
        db_config['OPTIONS'].pop('sslmode', None)
        db_config['OPTIONS'].pop('ssl-mode', None)
        
        db_config['OPTIONS']['ssl_mode'] = 'REQUIRED'
    
    DATABASES = {
        'default': db_config
    }
else:
    # 💻 CONFIGURACIÓN PARA LOCAL (Tu PC)
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.mysql',
            'NAME': os.environ.get('MYSQL_DATABASE', 'syma_db'),
            'USER': os.environ.get('MYSQL_USER', 'root'),
            'PASSWORD': os.environ.get('MYSQL_PASSWORD', ''),
            'HOST': os.environ.get('MYSQL_HOST', 'localhost'),
            'PORT': os.environ.get('MYSQL_PORT', '3306'),
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'es-co'

TIME_ZONE = 'America/Bogota'

USE_I18N = True

USE_TZ = True

# Configuración celery

CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
CELERY_RESULT_BACKEND = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
CELERY_ACCEPT_CONTENT = ['application/json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE

CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    # URLs firmadas de las fotos (core/almacenamiento.py): en memoria de cada proceso, nunca en Redis
    "urls_firmadas": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "urls-firmadas",
        "OPTIONS": {"MAX_ENTRIES": 5000},
    },
}

# Forzar a usar redis si el backend está configurado
if 'upstash' in CELERY_RESULT_BACKEND:
    CACHES["default"] = {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": CELERY_RESULT_BACKEND,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "IGNORE_EXCEPTIONS": True,   # si Redis no responde, el sitio sigue (solo se pierden los límites de intentos)
            "CONNECTION_POOL_KWARGS": {
                "ssl": True,
                "ssl_cert_reqs": "none",
            }
        }
    }


# ARCHIVOS ESTÁTICOS

STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticFiles')
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'
STATICFILES_DIRS = [os.path.join(BASE_DIR, "static")]

MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# Default primary key field type

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTH_USER_MODEL = 'usuario.Usuario'

AUTHENTICATION_BACKENDS = [
    'usuario.backends.CorreoBackend',
    'django.contrib.auth.backends.ModelBackend',
]

# --- CONFIGURACIÓN DE CORREO (BREVO API) ---
# Esto le dice a Django que use la API HTTPS en lugar del puerto 587
# En local se puede imprimir el correo en la terminal con EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "anymail.backends.brevo.EmailBackend")

ANYMAIL = {
    "BREVO_API_KEY": os.environ.get("BREVO_API_KEY"),
}

# Configuración predeterminada
DEFAULT_FROM_EMAIL = "sostenibilidad@syma.com.co"
SERVER_EMAIL = "sostenibilidad@syma.com.co"

LOGIN_URL = '/'
LOGIN_REDIRECT_URL = 'home'
LOGOUT_REDIRECT_URL = 'login'

SITE_ID = 2

# 1. ESTA ES LA LÍNEA QUE FALTA: Dile a Django que confíe en Nginx
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')


csrf_trusted = os.environ.get("CSRF_TRUSTED_ORIGINS")

if csrf_trusted:
    CSRF_TRUSTED_ORIGINS = csrf_trusted.split(",")
else:
    CSRF_TRUSTED_ORIGINS = []

if os.environ.get('App_Domain'):
    CSRF_TRUSTED_ORIGINS.append('https://' + os.environ['App_Domain'])

FILE_UPLOAD_MAX_MEMORY_SIZE = 52428800  # 50 MB
DATA_UPLOAD_MAX_MEMORY_SIZE = 10485760  # 10 MB: tope de lo que no son archivos (formularios, firmas dibujadas); los archivos se validan aparte

# --- BLINDAJE DE SEGURIDAD EXTRA ---
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000  # 1 año
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

import os

# --- CONFIGURACIÓN DE ALMACENAMIENTO (DIGITALOCEAN SPACES) ---
# Verificamos si las llaves existen en las variables de entorno
if 'AWS_ACCESS_KEY_ID' in os.environ:
    AWS_ACCESS_KEY_ID = os.environ.get('AWS_ACCESS_KEY_ID')
    AWS_SECRET_ACCESS_KEY = os.environ.get('AWS_SECRET_ACCESS_KEY')
    
    AWS_STORAGE_BUCKET_NAME = 'syma-media-files'
    AWS_S3_ENDPOINT_URL = 'https://nyc3.digitaloceanspaces.com'
    
    AWS_S3_OBJECT_PARAMETERS = {
        'CacheControl': 'max-age=86400',
    }
    
    AWS_LOCATION = 'media'
    AWS_DEFAULT_ACL = 'private'
    
    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
            "OPTIONS": {
                "location": AWS_LOCATION,
                "default_acl": AWS_DEFAULT_ACL,
            },
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        },
    }

    AWS_S3_FILE_OVERWRITE = False
    
    # URL Pública para las plantillas
    MEDIA_URL = f'{AWS_S3_ENDPOINT_URL}/{AWS_STORAGE_BUCKET_NAME}/{AWS_LOCATION}/'

else:
    # Configuración para cuando estás en tu PC local (sin nube)
    MEDIA_URL = '/media/'
    MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# ----------------------------------------------------
# CONFIGURACIÓN DE MULTIMEDIA (DJANGO 5+)
# ----------------------------------------------------
GS_BUCKET_NAME = 'syma-storage-anyi-2026'
GS_LOCATION = 'syma-media-files/media'  
GS_FILE_OVERWRITE = False
# URLs firmadas que vencen: firmas y fotos del personal no quedan públicas (el bucket debe ser privado)
GS_QUERYSTRING_AUTH = True
GS_EXPIRATION = timedelta(hours=1)
# En Cloud Run no hay clave privada (credentials.json no se sube): la URL se firma a través de la API IAM con la cuenta de servicio,
# que necesita el rol "Creador de tokens de cuenta de servicio". Con credentials.json (en el PC) se firma con esa clave.
GS_IAM_SIGN_BLOB = not os.path.exists(GOOGLE_CREDENTIALS_FILE)

STORAGES = {
    "default": {
        # GoogleCloudStorage con la URL firmada en caché (ver core/almacenamiento.py)
        "BACKEND": "core.almacenamiento.GoogleCloudStorageConCache",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

if DEBUG:
    # Para Django 4.1 o anteriores
    DEFAULT_FILE_STORAGE = 'django.core.files.storage.FileSystemStorage'
    
    # Para Django 4.2 o superiores
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }
    
    MEDIA_URL = '/media/'
    MEDIA_ROOT = os.path.join(BASE_DIR, 'media')


# REGISTRO DE ERRORES
# Con DEBUG=False Django solo manda las excepciones de una petición por correo a ADMINS (que no hay): sin esto un 500 no deja
# rastro. Así llegan a la salida estándar, que es lo que Cloud Run recoge en sus registros.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'consola': {'class': 'logging.StreamHandler'},
    },
    'loggers': {
        'django.request': {'handlers': ['consola'], 'level': 'ERROR', 'propagate': False},
    },
}
