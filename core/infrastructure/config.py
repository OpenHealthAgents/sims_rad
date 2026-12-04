"""
Core Infrastructure Settings and Environment Validation Schema.
Configured via Pydantic Settings v2.
"""
import json
from typing import Annotated, Any, List, Literal, Optional, Self
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from pydantic import (
    Field,
    PostgresDsn,
    RedisDsn,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def normalize_asyncpg_postgres_dsn(dsn: str) -> str:
    """
    Normalize a PostgreSQL connection string for SQLAlchemy + asyncpg (including Neon/Render URLs).

    Applies four adjustments:
    1. Strips surrounding quotes and optional leading `psql ` prefix (common when copying from Neon).
    2. Converts `postgres://` or `postgresql://` scheme to `postgresql+asyncpg://`.
    3. Replaces `sslmode=...` with `ssl=...` (e.g. `sslmode=require` -> `ssl=require`), since
       `asyncpg` expects `ssl` rather than libpq's `sslmode`.
    4. Removes `channel_binding` query parameters (e.g. `channel_binding=require`), which
       `asyncpg.connect()` rejects as an unexpected keyword argument.
    """
    raw = dsn.strip()
    if raw.lower().startswith("psql "):
        raw = raw[5:].strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
        raw = raw[1:-1].strip()
    if not raw:
        return raw

    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"

    query_params = parse_qsl(parts.query, keep_blank_values=True)
    has_ssl = any(k.lower() == "ssl" for k, _ in query_params)
    normalized_params = []
    for key, value in query_params:
        lower_key = key.lower()
        if lower_key == "channel_binding":
            # asyncpg rejects libpq's channel_binding keyword argument
            continue
        if lower_key == "sslmode":
            if not has_ssl:
                normalized_params.append(("ssl", value))
                has_ssl = True
            continue
        normalized_params.append((key, value))

    new_query = urlencode(normalized_params)
    return urlunsplit((scheme, parts.netloc, parts.path, new_query, parts.fragment))


class Settings(BaseSettings):
    """
    SIMS Radiology AI Operating Platform Settings.
    Strictly validates all required environment variables for on-prem enterprise deployment.
    """
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # General & Project
    PROJECT_NAME: str = Field(default="SIMS Radiology AI Operating Agentic Platform")
    ENVIRONMENT: Literal["development", "staging", "production", "test"] = Field(
        default="development"
    )
    API_V1_STR: str = Field(default="/api/v1")
    CORS_ORIGINS: Annotated[List[str], NoDecode] = Field(default=["*"])

    # Security & Authentication
    SECRET_KEY: str = Field(
        default="09d25e094faa6ca2556c818166b7a9563b93f7099f6f0f4caa6cf63b88e8d3e7",
        description="Cryptographic secret key for signing JWTs and session tokens",
    )
    SECURITY_ALGORITHM: str = Field(default="HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60 * 24)  # 24 hours

    # Database Configuration (PostgreSQL 16)
    POSTGRES_SERVER: str = Field(default="localhost")
    POSTGRES_PORT: int = Field(default=5432)
    POSTGRES_USER: str = Field(default="sims_user")
    POSTGRES_PASSWORD: str = Field(default="sims_secret_password")
    POSTGRES_DB: str = Field(default="sims_radiology")
    POSTGRES_DSN: Optional[PostgresDsn] = Field(default=None)

    # Celery & Redis Configuration
    REDIS_HOST: str = Field(default="localhost")
    REDIS_PORT: int = Field(default=6379)
    REDIS_PASSWORD: Optional[str] = Field(default=None)
    CELERY_BROKER_DSN: Optional[str] = Field(default=None)
    CELERY_RESULT_BACKEND_DSN: Optional[str] = Field(default=None)

    # Langfuse Observability & Evals
    LANGFUSE_HOST: str = Field(
        default="http://localhost:3000",
        description="Langfuse local server host URL",
    )
    LANGFUSE_PUBLIC_KEY: str = Field(
        default="pk-lf-sims-radiology-public-dev",
        description="Langfuse Public Key",
    )
    LANGFUSE_SECRET_KEY: str = Field(
        default="sk-lf-sims-radiology-secret-dev",
        description="Langfuse Secret Key",
    )
    LANGFUSE_ENABLED: bool = Field(default=True)

    # Kestra Orchestrator Host & Configuration
    KESTRA_API_HOST: str = Field(
        default="http://localhost:8080",
        description="Kestra standalone server host API endpoint",
    )
    KESTRA_NAMESPACE: str = Field(default="sims.radiology")
    KESTRA_TENANT_ID: Optional[str] = Field(default=None)

    # External Integration Adapters
    ORTHANC_DICOMWEB_URL: str = Field(
        default="http://localhost:8042/dicom-web",
        description="Orthanc PACS DICOMweb base endpoint",
    )
    BACKBONE_HMS_BASE_URL: str = Field(
        default="http://localhost:8081/api/v1",
        description="BackBone Hospital Management System endpoint",
    )
    CHARMHEALTH_BASE_URL: str = Field(
        default="http://localhost:8082/fhir/r4",
        description="CharmHealth EHR FHIR R4 endpoint",
    )

    @field_validator("ENVIRONMENT", mode="before")
    @classmethod
    def normalize_environment(cls, v: Any) -> Any:
        if isinstance(v, str):
            cleaned = v.strip().strip('"').strip("'").lower()
            aliases = {"prod": "production", "dev": "development", "stage": "staging"}
            return aliases.get(cleaned, cleaned or "development")
        return v

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: Any) -> List[str]:
        if v is None:
            return ["*"]
        if isinstance(v, list):
            return [str(item).strip() for item in v if str(item).strip()] or ["*"]
        if isinstance(v, str):
            cleaned = v.strip()
            if not cleaned:
                return ["*"]
            if cleaned.startswith("["):
                try:
                    parsed = json.loads(cleaned)
                    if isinstance(parsed, list):
                        return [str(item).strip() for item in parsed if str(item).strip()] or ["*"]
                except json.JSONDecodeError:
                    pass
            return [item.strip().strip('"').strip("'") for item in cleaned.split(",") if item.strip()] or ["*"]
        return ["*"]

    @field_validator("POSTGRES_PORT", mode="before")
    @classmethod
    def default_empty_pg_port(cls, v: Any) -> Any:
        if isinstance(v, str):
            cleaned = v.strip().strip('"').strip("'")
            return 5432 if not cleaned else cleaned
        return v

    @field_validator("REDIS_PORT", mode="before")
    @classmethod
    def default_empty_redis_port(cls, v: Any) -> Any:
        if isinstance(v, str):
            cleaned = v.strip().strip('"').strip("'")
            return 6379 if not cleaned else cleaned
        return v

    @field_validator("ACCESS_TOKEN_EXPIRE_MINUTES", mode="before")
    @classmethod
    def default_empty_token_ttl(cls, v: Any) -> Any:
        if isinstance(v, str):
            cleaned = v.strip().strip('"').strip("'")
            return 60 * 24 if not cleaned else cleaned
        return v

    @field_validator("LANGFUSE_ENABLED", mode="before")
    @classmethod
    def default_empty_langfuse_enabled(cls, v: Any) -> Any:
        if isinstance(v, str):
            cleaned = v.strip().strip('"').strip("'")
            return True if not cleaned else cleaned
        return v

    @field_validator("POSTGRES_DSN", mode="before")
    @classmethod
    def normalize_postgres_dsn(cls, v: Optional[str | PostgresDsn]) -> Optional[str | PostgresDsn]:
        """Normalize raw Neon/Postgres DSNs (scheme + asyncpg SSL params) on load."""
        if v is None:
            return None
        if isinstance(v, str):
            normalized = normalize_asyncpg_postgres_dsn(v)
            return normalized or None
        return normalize_asyncpg_postgres_dsn(str(v))

    @model_validator(mode="after")
    def assemble_dynamic_connections(self) -> Self:
        # Preserve an explicitly configured non-localhost POSTGRES_DSN (e.g., Neon URL on Render
        # where POSTGRES_SERVER is left unset). Otherwise assemble from POSTGRES_* components.
        dsn_str_current = str(self.POSTGRES_DSN) if self.POSTGRES_DSN is not None else ""
        if self.POSTGRES_DSN is None or (
            self.POSTGRES_SERVER != "localhost" and "localhost" in dsn_str_current
        ):
            dsn_str = (
                f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@"
                f"{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
            )
            self.POSTGRES_DSN = PostgresDsn(normalize_asyncpg_postgres_dsn(dsn_str))
        else:
            self.POSTGRES_DSN = PostgresDsn(normalize_asyncpg_postgres_dsn(dsn_str_current))

        auth = f":{self.REDIS_PASSWORD}@" if self.REDIS_PASSWORD else ""
        if self.CELERY_BROKER_DSN is None or self.REDIS_HOST != "localhost":
            self.CELERY_BROKER_DSN = f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/0"

        if self.CELERY_RESULT_BACKEND_DSN is None or self.REDIS_HOST != "localhost":
            self.CELERY_RESULT_BACKEND_DSN = f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/1"

        return self


# Global settings instance singleton
settings = Settings()
