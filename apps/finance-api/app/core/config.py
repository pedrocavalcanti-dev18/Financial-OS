from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FINANCE_",
        env_file=None,
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Finance PIX API"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "staging", "production"] = (
        "development"
    )
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    database_url: str = Field(
        ...,
        min_length=10,
        description="URL SQLAlchemy/psycopg do PostgreSQL (ex.: postgresql+psycopg://...)",
    )
    db_schema: str = Field(
        default="finance",
        pattern=r"^[a-z_][a-z0-9_]*$",
    )

    jwt_secret: str = Field(..., min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = Field(default=30, ge=1, le=1440)
    refresh_token_days: int = Field(default=7, ge=1, le=90)

    cors_origins: str = "http://localhost:3000"

    # Bootstrap seguro do primeiro admin: sem senha padrão no código/repositório.
    admin_email: str | None = None
    admin_password: str | None = None
    admin_name: str = "Administrador"

    # Armazenamento de documentos e OCR (Ordem 006 / nuvem Ordem 016)
    storage_backend: Literal["local", "supabase"] = "local"
    storage_dir: str = "/data/uploads"
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_bucket_documents: str = "finance-documents"
    supabase_bucket_avatars: str = "finance-avatars"
    supabase_bucket_exports: str = "finance-exports"
    supabase_timeout_seconds: int = Field(default=30, ge=5, le=120)
    max_upload_bytes: int = Field(
        default=10 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024
    )
    max_pdf_pages: int = Field(default=10, ge=1, le=100)
    ocr_lang: str = "por+eng"
    ocr_timeout_seconds: int = Field(default=120, ge=5, le=600)
    ocr_dpi: int = Field(default=200, ge=100, le=400)
    ocr_min_confidence: float = Field(default=0.55, ge=0.0, le=1.0)

    # Contas, verificação de e-mail, recuperação e segurança (Ordem 005.1)
    public_base_url: str = "http://localhost:3000"
    cookie_secure: bool | None = None  # None => Secure automático em produção
    cookie_samesite: str = "lax"
    password_min_length: int = Field(default=10, ge=8, le=128)

    login_max_attempts: int = Field(default=5, ge=1, le=50)
    login_lock_minutes: int = Field(default=15, ge=1, le=720)
    login_rate_limit_per_ip: int = Field(default=20, ge=1, le=1000)
    register_rate_limit_per_ip: int = Field(default=10, ge=1, le=500)
    verify_rate_limit_per_ip: int = Field(default=30, ge=1, le=1000)
    resend_rate_limit_per_ip: int = Field(default=10, ge=1, le=500)
    forgot_rate_limit_per_ip: int = Field(default=10, ge=1, le=500)
    auth_rate_window_seconds: int = Field(default=60, ge=1, le=86400)

    email_code_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    email_code_resend_cooldown_seconds: int = Field(default=60, ge=0, le=86400)
    email_code_max_resends_per_hour: int = Field(default=5, ge=1, le=100)
    email_code_max_attempts: int = Field(default=5, ge=1, le=50)
    password_reset_ttl_minutes: int = Field(default=30, ge=1, le=1440)
    password_reset_cooldown_seconds: int = Field(default=60, ge=0, le=86400)
    password_reset_max_per_hour: int = Field(default=5, ge=1, le=100)

    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_from_name: str = "Finance PIX"
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_timeout_seconds: int = Field(default=15, ge=1, le=120)
    dev_email_outbox_enabled: bool = False
    # Confiar em X-Forwarded-For/X-Forwarded-Proto somente para peers confiáveis
    # ou requisições autenticadas pelo proxy da Vercel (FINANCE_PROXY_SHARED_SECRET).
    trust_proxy_headers: bool = False
    trusted_proxy_ips: str = "127.0.0.1,::1"
    proxy_shared_secret: str | None = None

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        raw = value.strip()
        if raw.startswith("postgres://"):
            return "postgresql+psycopg://" + raw[len("postgres://") :]
        if raw.startswith("postgresql://"):
            return "postgresql+psycopg://" + raw[len("postgresql://") :]
        return raw

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        return value.upper()

    @field_validator(
        "admin_email",
        "admin_password",
        "smtp_host",
        "smtp_username",
        "smtp_password",
        "smtp_from_email",
        "supabase_url",
        "supabase_service_role_key",
        "proxy_shared_secret",
    )
    @classmethod
    def blank_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @property
    def trusted_proxy_ip_list(self) -> list[str]:
        return [
            item.strip()
            for item in self.trusted_proxy_ips.split(",")
            if item.strip()
        ]

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]

    @property
    def cookies_secure(self) -> bool:
        # Em produção o cookie Secure é obrigatório, independentemente do valor.
        if self.environment == "production":
            return True
        if self.cookie_secure is None:
            return False
        return self.cookie_secure

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from_email)

    @property
    def dev_outbox_allowed(self) -> bool:
        return self.dev_email_outbox_enabled and self.environment != "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
