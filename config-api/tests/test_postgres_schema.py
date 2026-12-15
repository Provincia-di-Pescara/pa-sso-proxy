"""Schema PostgreSQL: Alembic + ALTER di avvio producono i modelli.

Solo con TEST_DATABASE_URL=postgresql+asyncpg://… (job "pytest su PostgreSQL"
di ci.yml, in merge queue). Su SQLite la suite crea le tabelle con
create_all() dai modelli, quindi una migrazione dimenticata o diversa dal
modello (colonna, indice, vincolo, tipo) passerebbe i test e romperebbe la
produzione al primo deploy. Qui: database vuoto dedicato → alembic upgrade
head → ALTER idempotenti di app/main.py (come all'avvio di config-api) →
confronto con Base.metadata (autogenerate) → nessuna differenza nuova.
"""
import pathlib
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.conftest import ON_POSTGRES, TEST_DATABASE_URL

pytestmark = pytest.mark.skipif(not ON_POSTGRES, reason="solo con TEST_DATABASE_URL PostgreSQL")

ROOT = pathlib.Path(__file__).resolve().parents[1]

# Drift già presente al 2026-12-15 tra lo schema reale e i modelli: nullable
# dichiarati diversamente, un indice che esiste solo nel DB, un tipo
# TEXT/VARCHAR. Innocuo in produzione e non corretto qui (servirebbe una
# migrazione sul DB di produzione): congelato, così il test fallisce solo su
# differenze NUOVE. Chi lo sistema con una revisione Alembic toglie le voci.
KNOWN_DRIFT = {
    ("remove_index", "access_stats_monthly", "ix_access_stats_monthly_year_month"),
    ("modify_nullable", "ente_settings", "logo_url"),
    ("modify_nullable", "ente_settings", "favicon_url"),
    ("modify_nullable", "ente_settings", "privacy_url"),
    ("modify_nullable", "ente_settings", "legal_notes_url"),
    ("modify_nullable", "ente_settings", "accessibility_url"),
    ("modify_nullable", "ente_settings", "support_url"),
    ("modify_nullable", "jwk_keys", "created_at"),
    ("modify_nullable", "oidc_clients", "created_at"),
    ("modify_nullable", "oidc_clients", "updated_at"),
    ("modify_nullable", "spid_cert", "created_at"),
    ("modify_nullable", "spid_metadata_profile", "created_at"),
    ("modify_nullable", "spid_metadata_version", "created_at"),
    ("modify_type", "spid_idps", "registry_organization_name"),
}


@pytest.fixture
def empty_database(monkeypatch):
    base = make_url(TEST_DATABASE_URL).set(drivername="postgresql+psycopg2")
    name = f"alembic_{uuid.uuid4().hex[:12]}"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name)
    # alembic/env.py legge DATABASE_URL (asyncpg → psycopg2).
    monkeypatch.setenv("DATABASE_URL", url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False))
    try:
        yield url
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _alembic_config():
    from alembic.config import Config

    # Niente alembic.ini: fileConfig() riconfigurerebbe il logging di pytest.
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    return cfg


async def _startup_alters(url, monkeypatch):
    """Le ALTER idempotenti che config-api esegue all'avvio dopo Alembic."""
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.main as main

    engine = create_async_engine(url.set(drivername="postgresql+asyncpg"))
    monkeypatch.setattr(main, "engine", engine)
    try:
        await main._migrate_cie_oidc_columns()
        await main._migrate_client_secret_plain()
        await main._migrate_spid_registry_columns()
    finally:
        await engine.dispose()


def _key(op) -> tuple:
    """Differenza autogenerate → tupla stabile (operazione, tabella, oggetto)."""
    if isinstance(op, list):  # modify_*: lista di tuple per colonna
        op = op[0]
        return (op[0], op[2], op[3])
    kind, obj = op[0], op[1]
    if kind in ("add_column", "remove_column"):
        return (kind, op[2], op[3].name)
    if kind in ("add_index", "remove_index", "add_constraint", "remove_constraint"):
        return (kind, obj.table.name, obj.name)
    if kind in ("add_table", "remove_table"):
        return (kind, obj.name, None)
    return (kind, repr(obj), None)


async def test_migrations_match_models(empty_database, monkeypatch):
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.models import Base

    command.upgrade(_alembic_config(), "head")
    await _startup_alters(empty_database, monkeypatch)

    engine = create_engine(empty_database)
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(conn, opts={"compare_type": True})
            diff = compare_metadata(ctx, Base.metadata)
    finally:
        engine.dispose()
    found = {_key(op) for op in diff}
    new = sorted(found - KNOWN_DRIFT, key=repr)
    assert not new, ("schema reale diverso dai modelli (serve una revisione Alembic):\n"
                     + "\n".join(map(repr, new)))
    fixed = sorted(KNOWN_DRIFT - found, key=repr)
    assert not fixed, "drift corretto, togliere da KNOWN_DRIFT:\n" + "\n".join(map(repr, fixed))


def test_migrations_upgrade_is_idempotent(empty_database):
    from alembic import command

    cfg = _alembic_config()
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")  # secondo upgrade = no-op, come a ogni riavvio di config-api
