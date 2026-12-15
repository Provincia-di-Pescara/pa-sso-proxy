"""init_sentry con sentry-sdk 3 vero (requirements-dev.txt): opzioni passate,
eventi dai log ERROR e minimizzazione dati (niente corpi, cookie, query string,
utente, variabili locali)."""
import logging
import os
from unittest.mock import patch

import pytest
import sentry_sdk

from app.sentry import DATA_COLLECTION, init_sentry

DSN = "https://examplePublicKey@glitchtip.example.com/1"


@pytest.fixture(autouse=True)
def _no_client():
    yield
    client = sentry_sdk.get_client()
    if client.is_active():
        client.close(timeout=0)
    sentry_sdk.get_global_scope().set_client(None)


def test_init_sentry_disabled():
    with patch.dict(os.environ, {}, clear=True), patch("sentry_sdk.init") as init:
        init_sentry()
    init.assert_not_called()


@pytest.mark.parametrize("rate, expected", [("0.5", 0.5), ("invalid_float", 0.1)])
def test_init_sentry_options(rate, expected):
    env = {"SENTRY_DSN": DSN, "SENTRY_ENVIRONMENT": "staging", "SENTRY_TRACES_SAMPLE_RATE": rate}
    with patch.dict(os.environ, env, clear=True), \
            patch("app.version.get_release_version", return_value="v1.2.3"), \
            patch("sentry_sdk.init") as init:
        init_sentry()
    kwargs = init.call_args.kwargs
    assert kwargs["dsn"] == DSN
    assert kwargs["environment"] == "staging"
    assert kwargs["traces_sample_rate"] == expected
    assert kwargs["release"] == "config-api@v1.2.3"
    assert kwargs["data_collection"] is DATA_COLLECTION


def _real_init():
    """init_sentry con la init vera; before_send aggiunto per tenere gli eventi."""
    events = []
    real_init = sentry_sdk.init

    def init(**kwargs):
        return real_init(**kwargs, before_send=lambda event, hint: events.append(event))

    with (
        patch.dict(os.environ, {"SENTRY_DSN": DSN}, clear=True),
        patch("app.version.get_release_version", return_value="v1.2.3"),
        patch("sentry_sdk.init", side_effect=init),
    ):
        init_sentry()
    return sentry_sdk.get_client(), events


def test_data_collection_resolved_minimal():
    client, _ = _real_init()
    dc = client.options["data_collection"]
    assert dc["user_info"] is False
    assert dc["http_bodies"] == []
    assert dc["cookies"]["mode"] == "off"
    assert dc["url_query_params"]["mode"] == "off"
    assert dc["stack_frame_variables"] is False
    assert dc["database_query_data"] is False


def test_error_log_becomes_event_without_locals():
    _, events = _real_init()
    # Valore costruito a runtime: il contesto sorgente (righe di codice) resta
    # nell'evento, le variabili locali no.
    secret_local = "".join(["RSSM", "RA80A01H501U"])  # noqa: F841
    try:
        raise ValueError("boom")
    except ValueError:
        logging.getLogger("app.test").error("operazione fallita", exc_info=True)
    assert len(events) == 1
    event = events[0]
    assert event["logentry"]["message"] == "operazione fallita"
    assert "RSSMRA80A01H501U" not in repr(event)
    for value in event["exception"]["values"]:
        for frame in value["stacktrace"]["frames"]:
            assert "vars" not in frame


def test_warning_log_is_not_an_event():
    _, events = _real_init()
    logging.getLogger("app.test").warning("solo breadcrumb")
    assert events == []
