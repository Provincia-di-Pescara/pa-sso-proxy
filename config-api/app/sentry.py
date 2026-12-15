import logging
import os

logger = logging.getLogger(__name__)

# sentry-sdk 3: `send_default_pii` non esiste più e i default di `data_collection`
# raccolgono corpi HTTP (login admin, form con dati personali), cookie, utente e
# variabili locali senza filtro. Qui raccogliamo il minimo: niente corpi, cookie,
# query string, utente né variabili locali; header col filtro di default + IP.
# Stessa scelta in satosa/wsgi_sentry.py.
DATA_COLLECTION = {
    "user_info": False,
    "http_bodies": [],
    "cookies": {"mode": "off"},
    "url_query_params": {"mode": "off"},
    "http_headers": {
        "request": {"mode": "denylist", "terms": ["forwarded", "-ip", "remote-", "via", "-user", "cookie"]},
    },
    "graphql": {"document": False, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def logging_integration():
    """Eventi dai log ERROR+ come con sentry-sdk 2 (in 3 l'integrazione non è più
    automatica e `event_level` vale None); niente "Sentry logs" (`level=None`)."""
    from sentry_sdk.integrations.logging import LoggingIntegration

    return LoggingIntegration(event_level=logging.ERROR, level=None)


def init_sentry() -> None:
    """Inizializza Sentry SDK se SENTRY_DSN è definito nell'ambiente."""
    sentry_dsn = os.environ.get("SENTRY_DSN")
    if not sentry_dsn:
        logger.info("SENTRY_DSN non impostato, tracciamento Sentry disabilitato.")
        return

    try:
        import sentry_sdk
    except ImportError:
        logger.warning("sentry-sdk non installato nell'ambiente Python, tracciamento Sentry disabilitato.")
        return

    sentry_env = os.environ.get("SENTRY_ENVIRONMENT", "production")
    sample_rate_str = os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1")
    try:
        sample_rate = float(sample_rate_str)
    except ValueError:
        sample_rate = 0.1

    from app.version import get_release_version
    release = f"config-api@{get_release_version()}"

    sentry_sdk.init(
        dsn=sentry_dsn,
        environment=sentry_env,
        traces_sample_rate=sample_rate,
        release=release,
        data_collection=DATA_COLLECTION,
        integrations=[logging_integration()],
    )
    logger.info("Sentry inizializzato con successo (environment=%s, release=%s)", sentry_env, release)
