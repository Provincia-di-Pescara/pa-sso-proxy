import os

# Cookie di sessione senza flag Secure: httpx non lo rimanda su http://test.
# Va impostato prima dell'import di app.main (letto all'avvio).
os.environ.setdefault("SESSION_HTTPS_ONLY", "false")
# Chiave di cifratura dei secret client (app/secret_box.py).
os.environ.setdefault("SATOSA_HASH_SALT", "test-hash-salt")

import pytest
import pytest_asyncio
from sqlalchemy import JSON, Text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

# Default SQLite in memoria (veloce, nessun servizio). TEST_DATABASE_URL=
# postgresql+asyncpg://… (job "pytest su PostgreSQL" di ci.yml, in merge queue)
# fa girare la stessa suite sul DB di produzione, con i tipi veri (ARRAY,
# JSONB, ON CONFLICT): SQLite accetta cose che PostgreSQL rifiuta.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
ON_POSTGRES = TEST_DATABASE_URL.startswith("postgresql")

if not ON_POSTGRES:
    # Monkey-patch PostgreSQL types before importing models
    import sqlalchemy.dialects.postgresql as pg_dialect
    pg_dialect.ARRAY = lambda x, **kw: JSON()
    pg_dialect.JSONB = JSON

from app.models import Base


@pytest.fixture(autouse=True)
def _admin_2fa_disabled_by_default(monkeypatch):
    """I test esistenti fanno login con sola password: 2FA off salvo override esplicito."""
    monkeypatch.setenv("ADMIN_2FA_ENABLED", "false")
    monkeypatch.delenv("ADMIN_2FA_RESET", raising=False)


@pytest.fixture(autouse=True)
def _reset_admin_sessions():
    from app import admin_sessions
    admin_sessions.revoke_all()
    yield
    admin_sessions.revoke_all()


@pytest_asyncio.fixture(scope="function")
async def db_session():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()
