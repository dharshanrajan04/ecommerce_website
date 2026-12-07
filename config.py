import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    """Application configuration supporting SQLite (dev) and MySQL (prod)."""

    # Company Profile Metadata (APPLE BRAND SPICES)
    COMPANY_NAME = "APPLE BRAND SPICES"
    COMPANY_SHORT_NAME = "APPLE BRAND SPICES"
    COMPANY_SLOGAN_MAIN = "Nature to Your Kitchen"
    COMPANY_SLOGAN_SECOND = "Always Chef's Choice"
    COMPANY_TAGLINE = "Nature to Your Kitchen • Always Chef's Choice"
    COMPANY_PHONE = "9787727149"
    COMPANY_EMAIL = "applejayaprakash@gmail.com"
    COMPANY_ADDRESS = "Pallapalli X Road, Lakkinayakanpatti, Tirupattur – 635654, Tamil Nadu, India"
    COMPANY_GSTIN = ""

    # Security
    SECRET_KEY = os.environ.get("SECRET_KEY", "apple-brand-spices-dev-secret-key-2026")
    WTF_CSRF_TIME_LIMIT = 3600
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # OTP Settings (DEV_OTP_PREVIEW shows simulated SMS code in dev UI)
    OTP_EXPIRY_SECONDS = 300
    OTP_MAX_ATTEMPTS = 5
    DEV_OTP_PREVIEW = os.environ.get("DEV_OTP_PREVIEW", "true").lower() == "true"

    # Database: SQLite default, seamless migration to MySQL via DATABASE_URL
    # Example MySQL URL: mysql+pymysql://user:pass@localhost:3306/apple_brand_spices?charset=utf8mb4
    DEFAULT_SQLITE_PATH = os.path.join(BASE_DIR, "database", "ecommerce.db")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{DEFAULT_SQLITE_PATH}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
    }

    # File Uploads & Invoices
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads", "products")
    SEEDED_IMAGE_FOLDER = os.path.join(BASE_DIR, "static", "images", "products")
    INVOICE_FOLDER = os.path.join(BASE_DIR, "invoices")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB upload cap
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Catalogue Pagination (6 columns x 4 rows = 24 products per page)
    PRODUCTS_PER_PAGE = 24
    DEFAULT_TAX_RATE = 0.0
