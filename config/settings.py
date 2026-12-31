"""KidSathi API settings. Everything environment-specific is read from env vars."""

import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from corsheaders.defaults import default_headers
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)

# Login tokens are signed with this key. This repository's placeholder keys are public knowledge, so anyone could
# forge a login with them: outside development the app refuses to start without its own key.
DEV_SECRET_KEY = "dev-only-insecure-key-change-me-in-production-please"  # noqa: S105
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip() or DEV_SECRET_KEY
if not DEBUG and SECRET_KEY in {DEV_SECRET_KEY, "change-me"}:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY to a long random value (or DJANGO_DEBUG=true for development).")
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third party
    "rest_framework",
    "corsheaders",
    "drf_spectacular",
    # KidSathi modules
    "apps.core",
    "apps.accounts",
    "apps.schools",
    "apps.children",
    "apps.attendance",
    "apps.daily",
    "apps.messaging",
    "apps.billing",
    "apps.photos",
    "apps.transport",
    "apps.finance",
    "apps.notifications",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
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

DATABASES = {
    "default": dj_database_url.config(
        default=os.environ.get("DATABASE_URL", f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
        conn_max_age=60,
    )
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ne", "Nepali")]
TIME_ZONE = "Asia/Kathmandu"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
CORS_ALLOW_HEADERS = (*default_headers, "x-school-id")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "apps.core.schema.KidSathiAutoSchema",
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "PAGE_SIZE": 50,
    # How many of our own proxies (nginx, load balancer) stand in front of the app. Rate limits use the visitor's IP
    # address; without this, a visitor could send a fake X-Forwarded-For header and never be limited.
    "NUM_PROXIES": int(os.environ.get("NUM_PROXIES", "0")),
    "DEFAULT_THROTTLE_RATES": {"otp": "10/hour", "access_request": "5/hour", "public": "60/hour", "pilot": "5/hour"},
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "ROTATE_REFRESH_TOKENS": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "KidSathi API",
    "DESCRIPTION": "School–parent platform for Montessori schools in Nepal",
    "VERSION": "0.1.0",
}

# --- Pilot requests from the SyntaxEdge website ---------------------------------
# Shared secret the website sends in X-Pilot-Key. Empty = anyone may post (fine for local dev).
PILOT_API_KEY = os.environ.get("PILOT_API_KEY", "")
# Your phone: gets an SMS for every new pilot request. Empty = no SMS.
PILOT_NOTIFY_PHONE = os.environ.get("PILOT_NOTIFY_PHONE", "")

# --- OTP / SMS -------------------------------------------------------------
OTP_LENGTH = 6
OTP_TTL_SECONDS = int(os.environ.get("OTP_TTL_SECONDS", "300"))
OTP_MAX_ATTEMPTS = 3
# Wrong logins (SMS code or password): this many wrong tries lock the login.
# Each new lock lasts twice as long (max 24 h).
LOGIN_MAX_ATTEMPTS = int(os.environ.get("LOGIN_MAX_ATTEMPTS", "3"))
LOGIN_LOCK_MINUTES = int(os.environ.get("LOGIN_LOCK_MINUTES", "15"))
# Link in the SMS invite to new parents (Play Store / website). Leave empty to send the SMS without a link.
APP_DOWNLOAD_URL = os.environ.get("APP_DOWNLOAD_URL", "")
OTP_MAX_PER_HOUR = 5
# "console" (prints), "locmem" (tests), "sparrow" (Sparrow SMS, Nepal)
SMS_BACKEND = os.environ.get("SMS_BACKEND", "console")
SPARROW_SMS_TOKEN = os.environ.get("SPARROW_SMS_TOKEN", "")
SPARROW_SMS_FROM = os.environ.get("SPARROW_SMS_FROM", "KidSathi")

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
}

# --- Uploaded files (photos) ------------------------------------------------
# Local disk in development. In production this moves to S3 (private bucket).
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))
MEDIA_URL = "/media/"
PHOTO_MAX_UPLOAD_MB = 15

# --- Invoices -----------------------------------------------------------------
# Base address used in the PDF links sent to parents. Set it to the real domain once deployed.
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "http://localhost:8000")
INVOICE_LINK_DAYS = int(os.environ.get("INVOICE_LINK_DAYS", "90"))
