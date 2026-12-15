"""wsgi_sentry.py con sentry-sdk 3 (container satosa): eventi dai log ERROR,
minimizzazione dati, rumore escluso (bot scan, saml2.sigver).

Esegue il sorgente del modulo senza l'ultima riga (``from satosa.wsgi import
app``, che caricherebbe la config completa del proxy).
"""

import logging
import pathlib
from unittest.mock import patch

import pytest
import sentry_sdk

SOURCE = pathlib.Path("/satosa_proxy/wsgi_sentry.py")
DSN = "https://examplePublicKey@glitchtip.example.com/1"


@pytest.fixture
def events(monkeypatch):
    if not SOURCE.exists():
        pytest.skip("solo nel container satosa")
    monkeypatch.setenv("SENTRY_DSN", DSN)
    captured = []
    real_init = sentry_sdk.init

    def init(**kwargs):
        before_send = kwargs.pop("before_send")

        def keep(event, hint):
            event = before_send(event, hint)
            if event is not None:
                captured.append(event)
            return None

        return real_init(**kwargs, before_send=keep)

    source = SOURCE.read_text(encoding="utf-8").replace("from satosa.wsgi import app", "")
    with patch("sentry_sdk.init", side_effect=init):
        exec(compile(source, str(SOURCE), "exec"), {"__name__": "wsgi_sentry_test"})
    yield captured
    sentry_sdk.get_client().close(timeout=0)
    sentry_sdk.get_global_scope().set_client(None)


def test_data_collection_minimal(events):
    dc = sentry_sdk.get_client().options["data_collection"]
    assert dc["user_info"] is False
    assert dc["http_bodies"] == []
    assert dc["cookies"]["mode"] == "off"
    assert dc["url_query_params"]["mode"] == "off"
    assert dc["stack_frame_variables"] is False


def test_error_log_becomes_event(events):
    logging.getLogger("backends.spidsaml2").error("SignatureError: nessun certificato valido")
    assert [e["logentry"]["message"] for e in events] == ["SignatureError: nessun certificato valido"]


def test_noise_not_reported(events):
    logging.getLogger("saml2.sigver").error("check_signature failed with one cert")
    logging.getLogger("satosa.base").error("URL-path is not bound to any endpoint: wp-login.php")
    logging.getLogger("backends.spidsaml2").warning("solo breadcrumb")
    assert events == []
