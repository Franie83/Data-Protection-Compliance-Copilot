import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _database_url():
    """Return a SQLAlchemy-compatible database URL."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        database_path = BASE_DIR / "instance" / "compliance.db"
        return f"sqlite:///{database_path}"
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


def _absolute_path(variable, default):
    """Resolve configured storage paths relative to the project root."""
    path = Path(os.getenv(variable, str(default))).expanduser()
    if not path.is_absolute():
        path = BASE_DIR / path
    return str(path.resolve())


class Config:
    """Shared configuration for the DPCC Flask application."""

    SECRET_KEY = os.getenv("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    AI_PROVIDER = os.getenv("AI_PROVIDER", "auto").strip().lower()

    # Quick-access demo authentication is additionally guarded by DEBUG and
    # loopback-only request checks in the API. Production always has DEBUG=False.
    ENABLE_DEMO_LOGINS = os.getenv(
        "ENABLE_DEMO_LOGINS", "true"
    ).strip().lower() in {"1", "true", "yes", "on"}

    INSTANCE_FOLDER = _absolute_path("INSTANCE_FOLDER", BASE_DIR / "instance")
    UPLOAD_FOLDER = _absolute_path("UPLOAD_FOLDER", BASE_DIR / "uploads")
    REGULATIONS_FOLDER = _absolute_path(
        "REGULATIONS_FOLDER", BASE_DIR / "data" / "regulations"
    )
    CHROMA_PERSIST_DIR = _absolute_path(
        "CHROMA_PERSIST_DIR", BASE_DIR / "data" / "chroma_db"
    )
    CHROMA_PATH = CHROMA_PERSIST_DIR

    # Render local disks are not durable unless a persistent disk is configured.
    # Production deployments should use a durable object-storage backend.
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    S3_BUCKET = os.getenv("S3_BUCKET")
    S3_REGION = os.getenv("S3_REGION")
    S3_ENDPOINT_URL = os.getenv("S3_ENDPOINT_URL")
    S3_ACCESS_KEY_ID = os.getenv("S3_ACCESS_KEY_ID")
    S3_SECRET_ACCESS_KEY = os.getenv("S3_SECRET_ACCESS_KEY")

    PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY")
    PAYSTACK_PUBLIC_KEY = os.getenv("PAYSTACK_PUBLIC_KEY")
    # JSON map: {"package-code":{"amount_minor":12345,"currency":"NGN","description":"..."}}
    # Prices and currency are deliberately deployment-configured, never hard-coded.
    PAYSTACK_PACKAGES_JSON = os.getenv("PAYSTACK_PACKAGES_JSON", "")
    APP_URL = os.getenv("APP_URL", "").rstrip("/")

    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", str(32 * 1024 * 1024)))
    ALLOWED_EXTENSIONS = {"pdf", "docx", "xlsx", "xls", "csv"}

    REGULATIONS = {
        "ndpa_2023": "Nigeria Data Protection Act 2023",
        "gaid_2025": "General Application and Implementation Directive 2025",
    }

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"


class DevelopmentConfig(Config):
    DEBUG = True
    SECRET_KEY = Config.SECRET_KEY or "development-only-change-before-deployment"


class ProductionConfig(Config):
    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    SECRET_KEY = "test-only-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False


config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "default": DevelopmentConfig,
}
