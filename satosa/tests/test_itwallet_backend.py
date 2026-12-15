"""Backend IT-Wallet (backends.itwallet.ItWalletBackend): guard persona giuridica e
collaudo, appiattimento di place_of_birth.

Solo nel container satosa (pyeudiw + albero /satosa_proxy). Il backend reale
richiede config pyeudiw completa (trust federation, storage, chiavi): per i guard
basta un'istanza senza __init__ con ``config`` impostata; la delega al padre è
verificata patchando ``OpenID4VPBackend.start_auth``.
"""

from unittest.mock import MagicMock, patch

import pytest
from markupsafe import escape
from satosa.backends.base import BackendModule
from satosa.context import Context
from satosa.internal import InternalData

from backends import i18n
from backends.itwallet import ItWalletBackend, flatten_place_of_birth
from pyeudiw.satosa.backends.openid4vp.openid4vp import OpenID4VPBackend

PARENT_START_AUTH = "pyeudiw.satosa.backends.openid4vp.openid4vp.OpenID4VPBackend.start_auth"


@pytest.fixture(autouse=True)
def _error_template(tmp_path, monkeypatch):
    (tmp_path / "spid_login_error.html").write_text(
        "{{ lang }}|{{ message }}|{{ troubleshoot }}", encoding="utf-8"
    )
    monkeypatch.setenv("SATOSA_TEMPLATE_FOLDER", str(tmp_path))


def _backend(access=None):
    backend = object.__new__(ItWalletBackend)
    backend.config = {} if access is None else {"itwallet_access": access}
    return backend


def _context(client_id="app-x", scope="openid+profile"):
    ctx = Context()
    ctx.state = {"OIDC": {"oidc_request": f"client_id={client_id}&scope={scope}&state=y"}}
    ctx.http_headers = {"HTTP_ACCEPT_LANGUAGE": "it"}
    ctx.cookie = ""
    return ctx


def _assert_error_page(resp, key):
    assert resp.status.startswith("403")
    lang, message, troubleshoot = resp.message.decode("utf-8").split("|")
    assert lang == "it"
    assert message == str(escape(i18n.t("it", key)))
    assert troubleshoot == str(escape(i18n.t("it", f"{key}.troubleshoot")))


# --- Guard --------------------------------------------------------------------

def test_legal_entity_rejected():
    backend = _backend()
    with patch(PARENT_START_AUTH) as parent:
        resp = backend.start_auth(_context(scope="openid+legal_entity"), MagicMock())
    _assert_error_page(resp, "error.legal_entity_spid_only")
    parent.assert_not_called()


def test_legal_entity_checked_before_test_only():
    """Anche un client ammesso al collaudo non passa con legal_entity."""
    backend = _backend({"test_only": True, "allowed_client_ids": ["app-x"]})
    with patch(PARENT_START_AUTH) as parent:
        resp = backend.start_auth(
            _context(client_id="app-x", scope="openid+legal_entity"), MagicMock()
        )
    _assert_error_page(resp, "error.legal_entity_spid_only")
    parent.assert_not_called()


def test_test_only_blocks_production_client():
    backend = _backend({"test_only": True, "allowed_client_ids": ["app-collaudo"]})
    with patch(PARENT_START_AUTH) as parent:
        resp = backend.start_auth(_context(client_id="app-x"), MagicMock())
    _assert_error_page(resp, "error.itwallet_test_only")
    parent.assert_not_called()


def test_test_only_blocks_missing_client_id():
    backend = _backend({"test_only": True, "allowed_client_ids": []})
    ctx = _context()
    ctx.state = {}
    with patch(PARENT_START_AUTH) as parent:
        resp = backend.start_auth(ctx, MagicMock())
    _assert_error_page(resp, "error.itwallet_test_only")
    parent.assert_not_called()


@pytest.mark.parametrize("client_id", ["__spid_verifica__", "app-collaudo"])
def test_test_only_allows_verifica_and_listed(client_id):
    backend = _backend({"test_only": True, "allowed_client_ids": ["app-collaudo"]})
    ctx = _context(client_id=client_id)
    internal_request = MagicMock()
    with patch(PARENT_START_AUTH, return_value="WALLET_PAGE") as parent:
        resp = backend.start_auth(ctx, internal_request)
    assert resp == "WALLET_PAGE"
    parent.assert_called_once_with(ctx, internal_request)


@pytest.mark.parametrize("access", [None, {"test_only": False, "allowed_client_ids": []}])
def test_production_allows_any_client(access):
    backend = _backend(access)
    ctx = _context(client_id="app-x")
    internal_request = MagicMock()
    with patch(PARENT_START_AUTH, return_value="WALLET_PAGE") as parent:
        resp = backend.start_auth(ctx, internal_request)
    assert resp == "WALLET_PAGE"
    parent.assert_called_once_with(ctx, internal_request)


# --- place_of_birth -------------------------------------------------------------

@pytest.mark.parametrize(
    "value, expected",
    [
        ({"locality": "Roma"}, ["Roma"]),
        ([{"locality": "Roma"}], ["Roma"]),
        ([{"locality": "Roma", "country": "IT"}], ["Roma"]),
        (["Roma"], ["Roma"]),
        ("Roma", "Roma"),
    ],
)
def test_flatten_place_of_birth_shapes(value, expected):
    attributes = {"placeOfBirth": value, "fiscalnumber": ["X"], "address": [{"locality": "Y"}]}
    flatten_place_of_birth(attributes)
    assert attributes["placeOfBirth"] == expected
    assert attributes["fiscalnumber"] == ["X"]
    assert attributes["address"] == [{"locality": "Y"}]


def test_flatten_place_of_birth_without_locality_drops_attribute():
    attributes = {"placeOfBirth": [{"country": "IT"}], "fiscalnumber": ["X"]}
    flatten_place_of_birth(attributes)
    assert "placeOfBirth" not in attributes
    assert attributes["fiscalnumber"] == ["X"]


def test_flatten_place_of_birth_absent_is_noop():
    attributes = {"fiscalnumber": ["X"]}
    flatten_place_of_birth(attributes)
    assert attributes == {"fiscalnumber": ["X"]}


def _base_init(self, auth_req_callback_func, internal_attributes, config, base_url, name):
    BackendModule.__init__(self, auth_req_callback_func, internal_attributes, base_url, name)
    self.config = config


def _completion_backend(config):
    satosa_callback = MagicMock(return_value="FRONTEND")
    with patch.object(OpenID4VPBackend, "__init__", _base_init):
        backend = ItWalletBackend(
            satosa_callback, {"attributes": {}}, config, "https://h", "OpenID4VP"
        )
    return backend, satosa_callback


def _internal():
    internal = InternalData()
    internal.attributes = {"placeOfBirth": [{"locality": "Roma"}], "fiscalnumber": ["X"]}
    return internal


def test_auth_callback_flattens_before_satosa():
    """Il callback dato a pyeudiw (endpoint get-response) appiattisce prima di SATOSA."""
    backend, satosa_callback = _completion_backend({})
    internal = _internal()
    ctx = _context(client_id="app-x")
    assert backend.auth_callback_func(ctx, internal) == "FRONTEND"
    satosa_callback.assert_called_once_with(ctx, internal)
    assert internal.attributes == {"placeOfBirth": ["Roma"], "fiscalnumber": ["X"]}


def test_auth_callback_rejects_client_changed_after_start():
    """Wallet avviato da /verifica, poi nello stesso browser il login di un
    applicativo di produzione sostituisce la richiesta OIDC nello stato: al
    completamento l'identità di prova non va consegnata."""
    backend, satosa_callback = _completion_backend(
        {"itwallet_access": {"test_only": True, "allowed_client_ids": []}}
    )
    ctx = _context(client_id="__spid_verifica__")
    with patch(PARENT_START_AUTH, return_value="WALLET_PAGE"):
        assert backend.start_auth(ctx, MagicMock()) == "WALLET_PAGE"
    ctx.state = {"OIDC": {"oidc_request": "client_id=app-x&scope=openid+profile&state=z"}}
    resp = backend.auth_callback_func(ctx, _internal())
    _assert_error_page(resp, "error.itwallet_test_only")
    satosa_callback.assert_not_called()


def test_auth_callback_rejects_legal_entity_requested_after_start():
    backend, satosa_callback = _completion_backend({})
    ctx = _context(client_id="app-x", scope="openid+legal_entity")
    resp = backend.auth_callback_func(ctx, _internal())
    _assert_error_page(resp, "error.legal_entity_spid_only")
    satosa_callback.assert_not_called()


def test_auth_callback_allows_listed_client_in_test_only():
    backend, satosa_callback = _completion_backend(
        {"itwallet_access": {"test_only": True, "allowed_client_ids": ["app-collaudo"]}}
    )
    ctx = _context(client_id="app-collaudo")
    assert backend.auth_callback_func(ctx, _internal()) == "FRONTEND"
    satosa_callback.assert_called_once()


# --- Correzioni pyeudiw 2.15.0 ---------------------------------------------------

import asyncio
import base64
import json
from urllib.parse import parse_qs, urlsplit

from backends import itwallet as itwallet_module
from backends.itwallet import ItWalletFederationHandler
from pyeudiw.satosa.backends.openid4vp.endpoints import pre_request_endpoint
from pyeudiw.tools import utils as pyeudiw_utils
from pyeudiw.trust.exceptions import UnknownTrustAnchor
from pyeudiw.trust.handler.federation import FederationHandler


def _wallet_params(url):
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def test_request_uri_carries_state():
    """RPR-08: il wallet chiama request_uri così com'è, la sessione va nell'URI."""
    url = pre_request_endpoint.build_authorization_request_url("haip-vp", {
        "client_id": "openid_federation:https://sso.example.it/OpenID4VP",
        "request_uri": "https://sso.example.it/OpenID4VP/request-uri",
        "state": "abc-123",
        "request_uri_method": "get",
    })
    params = _wallet_params(url)
    assert url.startswith("haip-vp://?")
    assert params["state"] == "abc-123"
    assert params["request_uri"] == "https://sso.example.it/OpenID4VP/request-uri?state=abc-123"


def test_request_uri_existing_query_and_idempotent():
    url = pre_request_endpoint.build_authorization_request_url("haip-vp", {
        "request_uri": "https://h/request-uri?x=1&state=s1", "state": "s1",
    })
    assert _wallet_params(url)["request_uri"] == "https://h/request-uri?x=1&state=s1"
    url = pre_request_endpoint.build_authorization_request_url("haip-vp", {
        "request_uri": "https://h/request-uri?x=1", "state": "s2",
    })
    assert _wallet_params(url)["request_uri"] == "https://h/request-uri?x=1&state=s2"


def test_fixes_installed_once():
    build = pre_request_endpoint.build_authorization_request_url
    get_async = pyeudiw_utils.http_get_async
    itwallet_module._install_pyeudiw_fixes()
    assert pre_request_endpoint.build_authorization_request_url is build
    assert pyeudiw_utils.http_get_async is get_async


def test_http_get_async_does_not_mutate_caller_params():
    seen = {}

    async def fake(urls, httpc_params=None):
        httpc_params["session"]["timeout"] = object()
        seen["params"] = httpc_params
        return []

    params = {"connection": {"ssl": True}, "session": {"timeout": 6}}
    asyncio.run(itwallet_module._copy_httpc_params(fake)(["https://h"], params))
    assert params["session"]["timeout"] == 6
    assert seen["params"] is not params


def _jwt(payload):
    seg = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{seg({'alg': 'ES256'})}.{seg(payload)}.sig"


def _handler(trust_anchors):
    handler = object.__new__(ItWalletFederationHandler)
    handler.trust_anchors = trust_anchors
    handler.httpc_params = {"connection": {"ssl": True}, "session": {"timeout": 6}}
    return handler


TA = "https://ta.example.it"
TA_KEY = {"kty": "EC", "crv": "P-256", "x": "x", "y": "y", "kid": "ta"}


def test_trust_anchor_without_keys_reads_its_entity_configuration():
    handler = _handler({TA: []})
    ec = _jwt({"iss": TA, "sub": TA, "jwks": {"keys": [TA_KEY]}})
    chain = [_jwt({"iss": "https://rp", "sub": "https://rp"}), _jwt({"iss": TA, "sub": "https://rp"})]
    with patch("backends.itwallet.get_entity_configurations", return_value=[ec.encode()]) as fetch, \
            patch.object(FederationHandler, "validate_trust_material", return_value=(True, "ts")) as parent:
        assert handler.validate_trust_material(chain, "ts") == (True, "ts")
    fetch.assert_called_once_with(TA, handler.httpc_params, False)
    parent.assert_called_once_with(chain, "ts")
    assert handler.trust_anchors[TA] == [TA_KEY]


def test_trust_anchor_with_keys_not_fetched():
    handler = _handler({TA: [TA_KEY]})
    chain = [_jwt({"iss": TA, "sub": "https://rp"})]
    with patch("backends.itwallet.get_entity_configurations") as fetch, \
            patch.object(FederationHandler, "validate_trust_material", return_value=(True, "ts")):
        handler.validate_trust_material(chain, "ts")
    fetch.assert_not_called()


def test_trust_anchor_entity_configuration_wrong_subject_rejected():
    handler = _handler({TA: []})
    ec = _jwt({"iss": "https://other", "sub": "https://other", "jwks": {"keys": [TA_KEY]}})
    with patch("backends.itwallet.get_entity_configurations", return_value=[ec.encode()]), \
            patch.object(FederationHandler, "validate_trust_material") as parent:
        with pytest.raises(UnknownTrustAnchor):
            handler.validate_trust_material([_jwt({"iss": TA, "sub": "https://rp"})], "ts")
    parent.assert_not_called()
    assert handler.trust_anchors[TA] == []


def test_federation_handler_entity_id_without_prefix():
    def fake_init(self, *args, **kwargs):
        self.client_id = kwargs["client_id"]

    with patch.object(FederationHandler, "__init__", fake_init):
        handler = ItWalletFederationHandler(
            client_id="openid_federation:https://sso.example.it/OpenID4VP",
            entity_id="https://sso.example.it/OpenID4VP",
        )
    assert handler.client_id == "https://sso.example.it/OpenID4VP"
