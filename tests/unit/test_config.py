"""
Unit Tests: Pydantic Settings & Environment Validation Schema.
"""
from sqlalchemy.ext.asyncio import create_async_engine
from core.infrastructure.config import Settings, normalize_asyncpg_postgres_dsn


def test_settings_validation():
    s = Settings(
        POSTGRES_SERVER="db.hospital.internal",
        POSTGRES_PORT=5432,
        POSTGRES_USER="rad_user",
        POSTGRES_PASSWORD="rad_password",
        POSTGRES_DB="radiology_prod",
        REDIS_HOST="redis.hospital.internal",
        REDIS_PORT=6379,
        LANGFUSE_HOST="http://langfuse.hospital.internal:3000",
        KESTRA_API_HOST="http://kestra.hospital.internal:8080",
    )

    assert "postgresql+asyncpg://rad_user:rad_password@db.hospital.internal:5432/radiology_prod" in str(s.POSTGRES_DSN)
    assert "redis://redis.hospital.internal:6379/0" in str(s.CELERY_BROKER_DSN)
    assert s.LANGFUSE_HOST == "http://langfuse.hospital.internal:3000"
    assert s.KESTRA_API_HOST == "http://kestra.hospital.internal:8080"
    assert s.ACCESS_TOKEN_EXPIRE_MINUTES == 1440


def test_neon_asyncpg_dsn_normalization():
    raw_neon = (
        "postgresql://neondb_owner:supersecret@ep-cool-pooler.us-east-1.aws.neon.tech/"
        "neondb?sslmode=require&channel_binding=require"
    )
    normalized = normalize_asyncpg_postgres_dsn(raw_neon)
    assert normalized == (
        "postgresql+asyncpg://neondb_owner:supersecret@ep-cool-pooler.us-east-1.aws.neon.tech/"
        "neondb?ssl=require"
    )

    # Also verify postgres:// scheme and connect_args compatibility with SQLAlchemy asyncpg dialect
    engine = create_async_engine(normalize_asyncpg_postgres_dsn("postgres://u:p@ep-test.neon.tech/db?channel_binding=require&sslmode=require"))
    _, connect_kwargs = engine.dialect.create_connect_args(engine.url)
    assert connect_kwargs.get("ssl") == "require"
    assert "sslmode" not in connect_kwargs
    assert "channel_binding" not in connect_kwargs


def test_settings_preserves_explicit_neon_postgres_dsn():
    raw_neon = (
        "postgresql://neondb_owner:supersecret@ep-cool-pooler.us-east-1.aws.neon.tech/"
        "neondb?sslmode=require&channel_binding=require"
    )
    # Without POSTGRES_SERVER (Render direct POSTGRES_DSN case)
    s1 = Settings(POSTGRES_DSN=raw_neon)
    assert str(s1.POSTGRES_DSN) == (
        "postgresql+asyncpg://neondb_owner:supersecret@ep-cool-pooler.us-east-1.aws.neon.tech/"
        "neondb?ssl=require"
    )

    # Even if POSTGRES_SERVER happens to be non-localhost, explicit non-localhost POSTGRES_DSN is preserved
    s2 = Settings(POSTGRES_DSN=raw_neon, POSTGRES_SERVER="ignored.host.internal")
    assert str(s2.POSTGRES_DSN) == (
        "postgresql+asyncpg://neondb_owner:supersecret@ep-cool-pooler.us-east-1.aws.neon.tech/"
        "neondb?ssl=require"
    )


def test_settings_resilient_to_render_env_edge_cases(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", '"prod"')
    monkeypatch.setenv("CORS_ORIGINS", "https://sims-web.onrender.com, https://sims.internal")
    monkeypatch.setenv(
        "POSTGRES_DSN",
        "psql 'postgresql://neondb_owner:pw@ep-test.aws.neon.tech/neondb?sslmode=require&channel_binding=require'",
    )
    monkeypatch.setenv("POSTGRES_PORT", "")
    monkeypatch.setenv("REDIS_PORT", "")
    monkeypatch.setenv("LANGFUSE_ENABLED", "")

    s = Settings(_env_file=None)
    assert s.ENVIRONMENT == "production"
    assert s.CORS_ORIGINS == ["https://sims-web.onrender.com", "https://sims.internal"]
    assert str(s.POSTGRES_DSN) == "postgresql+asyncpg://neondb_owner:pw@ep-test.aws.neon.tech/neondb?ssl=require"
    assert s.POSTGRES_PORT == 5432
    assert s.REDIS_PORT == 6379
    assert s.LANGFUSE_ENABLED is True
