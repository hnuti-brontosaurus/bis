from glob import glob
from os import environ
from os.path import abspath, dirname, join

import sentry_sdk
from sentry_sdk.integrations.django import DjangoIntegration

BASE_DIR = dirname(dirname(abspath(__file__)))

SECRET_KEY = environ["SECRET_KEY"]

ENVIRONMENT = environ.get("ENVIRONMENT", "local")
assert ENVIRONMENT in ("local", "testing", "dev", "prod"), (
    f"Invalid ENVIRONMENT: {ENVIRONMENT!r}"
)

TESTING = ENVIRONMENT == "testing"
DEBUG = ENVIRONMENT in (
    "local",
    "testing",
)  # required name; Django reads settings.DEBUG natively

FULL_HOSTNAME = environ["FULL_HOSTNAME"]
ALLOWED_HOSTS = environ["ALLOWED_HOSTS"].split(",")

# linux
# sudo apt-get install binutils libproj-dev gdal-bin
# mac
# brew install postgresql
# brew install postgis
# brew install gdal
# brew install libgeoip
try:
    GDAL_LIBRARY_PATH = (
        glob("/usr/lib/libgdal.so.*") + glob("/usr/lib/*/libgdal.so.*")
    )[0]
    GEOS_LIBRARY_PATH = (
        glob("/usr/lib/libgeos_c.so.*") + glob("/usr/lib/*/libgeos_c.so.*")
    )[0]
except IndexError:
    pass

# Application definition

INSTALLED_APPS = [
    # 'dal',
    # 'dal_select2',
    "admin_numeric_filter",
    "project.apps.MyAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
    "rangefilter",
    "nested_admin",
    "rest_framework",
    "rest_framework_gis",
    "rest_framework.authtoken",
    "phonenumber_field",
    "corsheaders",
    "bis",
    "categories",
    "questionnaire",
    "feedback",
    "event",
    "other",
    "donations",
    "administration_units",
    "debug_toolbar",
    "login_code",
    "ecomail",
    "solo",
    "admin_auto_filters",
    "django_filters",
    "tinymce",
    "djangoql",
    "opportunities",
    "more_admin_filters",
    "regions",
    "drf_spectacular",
    "oauth2_provider",
    "oauth_dcr",
    "strawberry_django",
    "mcp_server",
    "game_book",
    "game_book_categories",
    "old_bis",
    "cookbook",
    "cookbook_categories",
    "nest_boxes",
    "django_bootstrap5",
    "django_cleanup.apps.CleanupConfig",  # needs to be last
]

MIDDLEWARE = [
    # The ingress sends /api/ straight to gunicorn, so nothing else compresses it
    "django.middleware.gzip.GZipMiddleware",
    "bis.middleware.RequestLogMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
if ENVIRONMENT in ("local", "testing"):
    # After GZipMiddleware: the toolbar edits the HTML it encodes
    MIDDLEWARE.insert(1, "bis.middleware.sql_middleware")
    MIDDLEWARE.insert(
        1,
        "debug_toolbar.middleware.DebugToolbarMiddleware",
    )

ROOT_URLCONF = "project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [join(BASE_DIR, "templates")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "project.wsgi.application"

# Database
# https://docs.djangoproject.com/en/2.1/ref/settings/#databases

DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "HOST": environ["DB_HOST"],
        "PORT": environ["DB_PORT"],
        "NAME": environ["DB_NAME"],
        "USER": environ["DB_USERNAME"],
        "PASSWORD": environ["DB_PASSWORD"],
        # JIT starts above a planner cost threshold, which correlated
        # subqueries over a whole table cross even under a LIMIT of 100: the
        # event changelist spent 1.4s compiling a query that ran in 10ms.
        "OPTIONS": {"options": "-c jit=off"},
    }
}

if TESTING:
    # Skip migrations on the test stack — `migrate --run-syncdb` creates
    # tables directly from current models against a fresh DB. Keeps the
    # cookbook e2e stack and pytest in sync (pytest sets the same flag
    # via pyproject.toml's `addopts = --no-migrations`).
    class _DisableMigrations(dict):
        def __contains__(self, item):
            return True

        def __getitem__(self, item):
            return None

    MIGRATION_MODULES = _DisableMigrations()

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

if ENVIRONMENT in ("dev", "prod"):
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": "redis://redis:6379/1",
        }
    }
    SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTHENTICATION_BACKENDS = ["bis.auth_backend.BISBackend"]

LANGUAGE_CODE = "cs"
TIME_ZONE = "Europe/Prague"
USE_I18N = True
USE_TZ = True
DATE_FORMAT = "j. n. Y"
SHORT_DATE_FORMAT = DATE_FORMAT
DATE_INPUT_FORMATS = [
    "%d. %m. %Y",
    "%d.%m.%Y",
    "%Y-%m-%d",
]
TIME_FORMAT = "G:i"
TIME_INPUT_FORMATS = [
    "%H:%M:%S",
    "%H:%M:%S.%f",
    "%H:%M",
]
DATETIME_FORMAT = f"{DATE_FORMAT}, {TIME_FORMAT}"
SHORT_DATETIME_FORMAT = DATETIME_FORMAT
DATETIME_INPUT_FORMATS = [
    date_format + separator + time_format
    for date_format in DATE_INPUT_FORMATS
    for separator in [" ", ", "]
    for time_format in TIME_INPUT_FORMATS
]


STATIC_URL = "/backend_static/"
MEDIA_URL = "/media/"

STATIC_ROOT = join(BASE_DIR, "backend_static")
MEDIA_ROOT = join(BASE_DIR, "media")

# Above the ingress' proxy-body-size (25M) so nginx is what rejects oversized
# uploads, with a 413 rather than a Django 400.
DATA_UPLOAD_MAX_MEMORY_SIZE = 30 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 100000
FILE_UPLOAD_MAX_MEMORY_SIZE = DATA_UPLOAD_MAX_MEMORY_SIZE

#
REST_FRAMEWORK = {
    "DEFAULT_FILTER_BACKENDS": [
        "rest_framework.filters.SearchFilter",
        "django_filters.rest_framework.DjangoFilterBackend",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PAGINATION_CLASS": "api.helpers.Pagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}
TOKEN_EXPIRE_AFTER_INACTIVITY_SECONDS = 20 * 60

# OAuth2 Provider settings (django-oauth-toolkit)
OAUTH2_PROVIDER = {
    "SCOPES": {
        "mcp": "MCP server access",
    },
    "ACCESS_TOKEN_EXPIRE_SECONDS": None,
    "REFRESH_TOKEN_EXPIRE_SECONDS": None,
    "ROTATE_REFRESH_TOKEN": False,
    "ALLOWED_REDIRECT_URI_SCHEMES": (
        ["https", "http"] if ENVIRONMENT in ("local", "testing") else ["https"]
    ),
    # PKCE is required for public clients
    "PKCE_REQUIRED": True,
}

# Dynamic Client Registration settings (for Claude AI integration)
OAUTH2_DCR = {
    "OPEN_REGISTRATION": True,  # Allow clients to register without authentication
    "DEFAULT_SCOPES": ["mcp"],
    "ALLOWED_GRANT_TYPES": [
        "authorization_code",
    ],
}

# MCP Server settings
DJANGO_MCP_GLOBAL_SERVER_CONFIG = {
    "name": "bis-mcp",
    "instructions": (
        "BIS (Brontosaurus Information System) MCP server.\n\n"
        "Use the `query` tool to execute GraphQL queries. Before the first query on a root, "
        "call `schema` with the roots it uses to get their types. "
        "Request only the fields you need.\n"
        "DB joins are automatically optimized based on your query.\n\n"
        "COUNTING: use the `aggregate` root instead of listing rows, e.g.\n"
        '{aggregate(dataset: EVENTS, filters: {start__year: 2024}, groupBy: ["category__slug"], '
        'sumOf: ["record__total_hours_worked"])}\n\n'
        "FILTERING: `filters` is a JSON dict of Django ORM lookups on the root model, e.g.\n"
        '{start__year: 2024, category__slug: "public__volunteering"}. '
        "`ordering` takes Django order_by fields. At most 1000 rows per request; page with offset.\n\n"
        "EXPORT: Set export=true to export matching data as XLSX (with full PII) to your email.\n"
        "The bot accounts have no inbox to read: they must pass export_to, the email of a "
        "person who can see all data.\n\n"
        "Health data is never returned. Personal data (names, emails, phones, birthdays, "
        "addresses, notes) is returned only to accounts allowed to see it; querying, filtering "
        "or ordering by it fails for everyone else, who see people as anonymous users with a birth year "
        "and region. Answers to questionnaire and feedback questions that ask for health or "
        "personal data the account cannot see are null.\n"
        "Results are limited to what the authenticated user has permission to view.\n\n"
        "LOGS: the `logs` tool searches the application logs (superusers only). "
        'Start with group_by: ["message"] to see what is there.'
    ),
    "stateless": False,
}

DJANGO_MCP_AUTHENTICATION_CLASSES = [
    "oauth2_provider.contrib.rest_framework.OAuth2Authentication",
]

SPECTACULAR_SETTINGS = {
    "TITLE": "BIS API",
    "DESCRIPTION": "API Brontosauřího informačního systému, veřejné pro web, interní pro frontend",
    "VERSION": "1.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# API settings
API_BASE = environ["API_BASE"]

if ENVIRONMENT in ("dev", "prod"):
    CSRF_TRUSTED_ORIGINS = [FULL_HOSTNAME]
    CORS_ALLOWED_ORIGINS = [FULL_HOSTNAME]

    if ENVIRONMENT == "dev":
        CSRF_TRUSTED_ORIGINS += ["http://localhost", "http://localhost:3000"]
        CORS_ALLOWED_ORIGINS += ["http://localhost", "http://localhost:3000"]

    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Django's default, same-origin, sends no Referer to other sites, and the OSM
# tiles of the admin's map widget refuse requests without one (tile usage policy)
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# phonenumber_field
PHONENUMBER_DEFAULT_REGION = "CZ"
PHONENUMBER_DEFAULT_FORMAT = "INTERNATIONAL"

# sentry.io logging
if ENVIRONMENT in ("dev", "prod"):
    sentry_sdk.init(
        dsn=environ["SENTRY_DSN"],
        integrations=[DjangoIntegration()],
        # Set traces_sample_rate to 1.0 to capture 100%
        # of transactions for performance monitoring.
        # We recommend adjusting this value in production.
        traces_sample_rate=0.0,
        # If you wish to associate users to errors (assuming you are using
        # django.contrib.auth) you may enable sending PII data.
        send_default_pii=True,
        environment=ENVIRONMENT,
    )

# app
APP_NAME = environ["APP_NAME"]

EMAIL = environ["EMAIL"]

AUTH_USER_MODEL = "bis.User"

SKIP_VALIDATION = False

ECOMAIL_API_KEY = environ["ECOMAIL_API_KEY"]
ECOMAIL_LIST_ID = int(environ.get("ECOMAIL_LIST_ID", 70))

# darujme
DARUJME_API_KEY = environ.get("DARUJME_API_KEY")
DARUJME_SECRET = environ.get("DARUJME_SECRET")

HCAPTCHA_SECRET = environ["HCAPTCHA_SECRET"]
GROQ_API_KEY = environ["GROQ_API_KEY"]
GOOGLE_CREDENTIALS = environ.get("GOOGLE_CREDENTIALS")
GOOGLE_SHARED_DRIVE_ID = "0APUaw_FPCiv7Uk9PVA"

if ENVIRONMENT in ("local", "testing"):
    import socket

    hostname, _, ips = socket.gethostbyname_ex(socket.gethostname())
    INTERNAL_IPS = [ip[: ip.rfind(".")] + ".1" for ip in ips] + [
        "127.0.0.1",
        "10.0.2.2",
    ]
    DEBUG_TOOLBAR_CONFIG = {"PROFILER_MAX_DEPTH": 20}

TINYMCE_DEFAULT_CONFIG = {
    "menubar": False,
    "statusbar": False,
    "height": 200,
    "plugins": "autolink,lists,link,image,charmap,preview,searchreplace,"
    "fullscreen,paste,code,help,wordcount,media",
    "toolbar": "undo redo | formatselect | bold italic | "
    "bullist numlist | link emoticons | fullscreen removeformat | help",
    "toolbar_mode": "wrap",
    "block_formats": "Paragraph=p; Nadpis=h3",
    "fontsize_formats": "12pt",
}

TINYMCE_EXTRA_MEDIA = {
    "js": ["tinymce_dark_mode.js"],
    "css": {"all": ["tinymce.css"]},
}

THUMBNAIL_SIZES = {
    "small": 352,
    "medium": 720,
    "large": 1920,
}

BOOTSTRAP5 = {
    "required_css_class": "required",
    "field_renderers": {
        "default": "game_book.filters.GameBookFieldRenderer",
    },
}
LOGIN_URL = "/logout"

# Read back through the MCP `logs` tool, see bis/logs.py
LOG_DIR = join(BASE_DIR, "logs", "backend")

LOGGING = {
    "version": 1,
    # runserver configures logging twice; the default would disable, on the
    # second pass, every logger a module had created in between
    "disable_existing_loggers": False,
    "formatters": {
        "console": {"()": "bis.logs.ConsoleFormatter"},
        "json": {"()": "bis.logs.JsonFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "console",
        },
        "file": {
            "()": "bis.logs.HourlyFileHandler",
            "directory": LOG_DIR,
            "formatter": "json",
        },
    },
    "root": {
        "handlers": ["console", "file"],
        "level": "INFO",
    },
    "loggers": {
        # drops the console handler of Django's default config, which would
        # print every record a second time
        "django": {"level": "INFO"},
        "django.server": {"level": "CRITICAL"},
        "fontTools": {"level": "WARNING"},
        # puts the path in the message; RequestLogMiddleware logs the same
        # responses and exceptions under a message that can be filtered on
        "django.request": {"level": "CRITICAL"},
    },
}
