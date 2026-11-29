"""Test del modulo oidc_frontend_ext.py generato per SATOSA.

satosa e oic non sono disponibili in config-api: stub in sys.modules, poi si
carica il sorgente generato (_OIDC_FRONTEND_EXT_PY). La verifica con SATOSA
vero è nello smoke/e2e (immagine satosa).
"""
import importlib.util
import json
import sys
import types

import pytest

from app.satosa_config_generator import _OIDC_FRONTEND_EXT_PY, _oidc_frontend_yaml

# Mappatura standard OIDC Core 5.4 (come oic.oic.scope2claims) + extra_scopes.
_STANDARD = {
    "openid": ["sub"],
    "profile": ["name", "given_name", "family_name", "middle_name", "nickname", "profile",
                "picture", "website", "gender", "birthdate", "zoneinfo", "locale",
                "updated_at", "preferred_username"],
    "email": ["email", "email_verified"],
    "address": ["address"],
    "phone": ["phone_number", "phone_number_verified"],
}


def _scope2claims(scopes, extra_scope_dict=None):
    mapping = dict(_STANDARD)
    mapping.update(extra_scope_dict or {})
    return {c: None for s in scopes for c in mapping.get(s, [])}


class _Resp:
    def __init__(self, message="", status="200 OK", **kw):
        self.message, self.status = message, status


class _SeeOther(_Resp):
    def __init__(self, location):
        super().__init__(status="303 See Other")
        self.location = location


class _BaseFrontend:
    name = "OIDC"

    def handle_authn_request(self, context):
        return ("super", dict(context.request))

    def _get_authn_request_from_state(self, state):
        return dict(state[self.name]["oidc_request"])

    def handle_authn_response(self, context, internal_resp):
        if internal_resp == "boom":
            raise RuntimeError("authorize failed")
        del context.state[self.name]
        return _SeeOther("https://app.example.it/cb?code=x")


class _FakeRedis:
    def __init__(self, fail=False):
        self.data, self.calls, self.fail = {}, [], fail

    def exists(self, key):
        if self.fail:
            raise ConnectionError("redis down")
        return int(key in self.data)

    def set(self, key, value, nx=False, ex=None):
        if self.fail:
            raise ConnectionError("redis down")
        self.calls.append((key, nx, ex))
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True


_RENDERED = []


def _render_proxy_error(context, error, status="403", **kw):
    _RENDERED.append({"error": error, "status": status, **kw})
    return _Resp(message="error-page", status=status)


@pytest.fixture
def ext(tmp_path, monkeypatch):
    oic = types.ModuleType("oic")
    oic_oic = types.ModuleType("oic.oic")
    oic_oic.scope2claims = _scope2claims
    fe = types.ModuleType("satosa.frontends.openid_connect")
    fe.OpenIDConnectFrontend = _BaseFrontend
    resp = types.ModuleType("satosa.response")
    resp.SeeOther, resp.Response = _SeeOther, _Resp
    perr = types.ModuleType("backends.proxy_errors")
    perr.render_proxy_error = _render_proxy_error
    _RENDERED.clear()
    for name, mod in {
        "oic": oic, "oic.oic": oic_oic, "satosa": types.ModuleType("satosa"),
        "satosa.frontends": types.ModuleType("satosa.frontends"),
        "satosa.frontends.openid_connect": fe, "satosa.response": resp,
        "backends": types.ModuleType("backends"), "backends.proxy_errors": perr,
    }.items():
        monkeypatch.setitem(sys.modules, name, mod)
    path = tmp_path / "oidc_frontend_ext.py"
    path.write_text(_OIDC_FRONTEND_EXT_PY, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("oidc_frontend_ext_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EXTRA = _oidc_frontend_yaml("sso.example.it")["config"]["provider"]["extra_scopes"]
CLIENTS = {
    "app-min": {"allowed_scopes": ["openid"], "redirect_uris": ["https://app.example.it/cb"]},
    "app-profile": {"allowed_scopes": ["openid", "profile"], "redirect_uris": ["https://b.example.it:8443/x"]},
}


def _frontend(ext):
    fe = ext.OIDCFrontendWithEndSession()
    fe.provider = types.SimpleNamespace(clients=CLIENTS)
    fe.config = {"provider": {"extra_scopes": EXTRA}}
    return fe


def _ctx(**params):
    return types.SimpleNamespace(request=params)


# --- scope / claims ------------------------------------------------------------

def test_scopes_outside_allowed_are_dropped(ext):
    req = {"client_id": "app-min", "scope": "openid profile email legal_entity"}
    dropped, _ = ext.filter_authn_request(req, CLIENTS["app-min"], EXTRA, _scope2claims)
    assert req["scope"] == "openid"
    assert dropped == ["profile", "email", "legal_entity"]


def test_claims_param_limited_to_allowed_scopes(ext):
    claims = {"userinfo": {"fiscal_number": {"essential": True}, "company_name": None, "sub": None},
              "id_token": {"email": None}}
    req = {"scope": "openid", "claims": json.dumps(claims)}
    _, dropped = ext.filter_authn_request(req, CLIENTS["app-min"], EXTRA, _scope2claims)
    assert json.loads(req["claims"]) == {"userinfo": {"sub": None}}
    assert set(dropped) == {"fiscal_number", "company_name", "email"}


def test_profile_allows_fiscal_number_not_company(ext):
    claims = {"userinfo": {"fiscal_number": None, "company_name": None, "given_name": None}}
    req = {"scope": "openid profile legal_entity", "claims": json.dumps(claims)}
    ext.filter_authn_request(req, CLIENTS["app-profile"], EXTRA, _scope2claims)
    assert req["scope"] == "openid profile"
    assert json.loads(req["claims"]) == {"userinfo": {"fiscal_number": None, "given_name": None}}


def test_claims_fully_dropped_removes_param(ext):
    req = {"scope": "openid", "claims": json.dumps({"userinfo": {"email": None}})}
    ext.filter_authn_request(req, CLIENTS["app-min"], EXTRA, _scope2claims)
    assert "claims" not in req


def test_invalid_claims_removed(ext):
    for raw in ("not json", "[1,2]", '"x"'):
        req = {"scope": "openid", "claims": raw}
        ext.filter_authn_request(req, CLIENTS["app-min"], EXTRA, _scope2claims)
        assert "claims" not in req


def test_client_without_allowed_scopes_untouched(ext):
    req = {"scope": "openid profile", "claims": "{}"}
    assert ext.filter_authn_request(req, {"redirect_uris": []}, EXTRA, _scope2claims) == ([], [])
    assert ext.filter_authn_request(req, None, EXTRA, _scope2claims) == ([], [])
    assert req == {"scope": "openid profile", "claims": "{}"}


def test_list_values_handled(ext):
    req = {"scope": ["openid email"]}
    ext.filter_authn_request(req, CLIENTS["app-min"], EXTRA, _scope2claims)
    assert req["scope"] == "openid"


def test_handle_authn_request_filters_before_super(ext):
    fe = _frontend(ext)
    tag, seen = fe.handle_authn_request(_ctx(client_id="app-min", scope="openid email"))
    assert tag == "super" and seen["scope"] == "openid"


def test_handle_authn_request_unknown_client_passthrough(ext):
    fe = _frontend(ext)
    _, seen = fe.handle_authn_request(_ctx(client_id="nope", scope="openid email"))
    assert seen["scope"] == "openid email"  # pyop rifiuta il client sconosciuto


def test_dropped_scopes_reported_to_config_api(ext, monkeypatch):
    sent = []
    monkeypatch.setattr(ext, "report_dropped", lambda *a: sent.append(a))
    fe = _frontend(ext)
    fe.handle_authn_request(_ctx(client_id="app-min", scope="openid legal_entity"))
    fe.handle_authn_request(_ctx(client_id="app-min", scope="openid"))  # niente da segnalare
    assert sent == [("app-min", ["legal_entity"], [])]


def test_report_posts_in_background(ext, monkeypatch):
    posted = []

    class _Resp:
        def close(self):
            pass

    def fake_urlopen(req, timeout):
        posted.append((req.full_url, json.loads(req.data), timeout))
        return _Resp()

    monkeypatch.setattr(ext.urllib.request, "urlopen", fake_urlopen)
    started = []
    real_thread = ext.threading.Thread

    def thread(*a, **kw):
        t = real_thread(*a, **kw)
        started.append(t)
        return t

    monkeypatch.setattr(ext.threading, "Thread", thread)
    ext.report_dropped("app-min", ["legal_entity"], ["company_name"])
    started[0].join(2)
    assert started[0].daemon
    assert posted == [(ext.REPORT_URL, {"client_id": "app-min", "scopes": ["legal_entity"],
                                        "claims": ["company_name"]}, 2)]
    assert ext.REPORT_URL.endswith("/internal/scope-rejected")


def test_report_errors_ignored(ext, monkeypatch):
    def boom(*a, **kw):
        raise OSError("config-api giù")

    monkeypatch.setattr(ext.urllib.request, "urlopen", boom)
    ext._post_report({"client_id": "x", "scopes": [], "claims": []})  # nessuna eccezione


def test_generated_client_db_has_allowed_scopes():
    """Il filtro legge allowed_scopes dal client db scritto dal generatore."""
    import inspect
    from app import satosa_config_generator as g
    src = inspect.getsource(g.generate_satosa_config)
    assert '"allowed_scopes": list(c.allowed_scopes)' in src


# --- end_session ---------------------------------------------------------------

@pytest.mark.parametrize("uri,ok", [
    ("https://app.example.it/logged-out", True),
    ("https://APP.example.it:443/x?y=1", True),
    ("https://b.example.it:8443/bye", True),
    ("https://b.example.it/bye", False),           # porta diversa
    ("http://app.example.it/x", False),            # schema diverso
    ("https://phishing.example/login", False),
    ("https://app.example.it.evil.com/", False),
    ("https://evil.com@app.example.it.x/", False),
    ("javascript:alert(1)", False),
    ("//app.example.it/x", False),
    ("https://app.example.it:99999/", False),
    ("", False),
])
def test_logout_redirect_allowed(ext, uri, ok):
    assert ext.logout_redirect_allowed(uri, CLIENTS) is ok


def test_end_session_open_redirect_blocked(ext):
    fe = _frontend(ext)
    r = fe.end_session(_ctx(post_logout_redirect_uri="https://phishing.example/login"))
    assert r.status == "200 OK" and not hasattr(r, "location")
    r = fe.end_session(_ctx(post_logout_redirect_uri=["https://app.example.it/bye"]))
    assert r.status == "303 See Other" and r.location == "https://app.example.it/bye"
    assert fe.end_session(_ctx()).status == "200 OK"


# --- richiesta di login già completata (riaperta dalla cronologia) ------------

REQ = {
    "client_id": "app-min", "response_type": "code", "scope": "openid",
    "redirect_uri": "https://app.example.it/cb", "state": "s-1",
    "code_challenge": "cc-1", "code_challenge_method": "S256",
}


def _done_frontend(ext, store=None, clients=None):
    fe = _frontend(ext)
    if clients is not None:
        fe.provider = types.SimpleNamespace(clients=clients)
    fe._done = store if store is not None else _FakeRedis()
    return fe


def _complete(fe, req):
    ctx = types.SimpleNamespace(request=None, state={"OIDC": {"oidc_request": dict(req)}})
    return fe.handle_authn_response(ctx, "internal")


def test_completed_request_marked_once_with_ttl(ext):
    fe = _done_frontend(ext)
    r = _complete(fe, REQ)
    assert r.status == "303 See Other"
    (key, nx, ex), = fe._done.calls
    assert key.startswith("oidc:done:") and nx is True and ex == 7 * 24 * 3600
    assert "s-1" not in key  # impronta, non i valori in chiaro


def test_failed_response_not_marked(ext):
    fe = _done_frontend(ext)
    ctx = types.SimpleNamespace(request=None, state={"OIDC": {"oidc_request": dict(REQ)}})
    with pytest.raises(RuntimeError):
        fe.handle_authn_response(ctx, "boom")
    assert fe._done.data == {}


def test_reused_request_shows_error_page_before_discovery(ext):
    fe = _done_frontend(ext)
    _complete(fe, REQ)
    r = fe.handle_authn_request(_ctx(**{k: [v] for k, v in REQ.items()}))
    assert r.message == "error-page" and r.status == "400 Bad Request"
    page, = _RENDERED
    assert page["error"]["message_key"] == "error.oidc.request_reused"
    assert page["error"]["troubleshoot_key"] == "error.oidc.request_reused.troubleshoot"
    assert page["cancel_url"] == "https://app.example.it/"
    assert page["cancel_label_key"] == "error.button.back_to_app"
    assert page["hide_retry"] is True


def test_new_attempt_same_client_not_blocked(ext):
    fe = _done_frontend(ext)
    _complete(fe, REQ)
    r = fe.handle_authn_request(_ctx(**dict(REQ, state="s-2", code_challenge="cc-2")))
    assert r[0] == "super" and not _RENDERED


@pytest.mark.parametrize("drop", [("code_challenge", "code_challenge_method"), ("state",)])
def test_requests_without_random_parts_not_checked(ext, drop):
    """state fisso senza PKCE/nonce: due login legittimi sarebbero identici."""
    req = {k: v for k, v in REQ.items() if k not in drop}
    fe = _done_frontend(ext)
    _complete(fe, req)
    assert fe._done.data == {}
    assert fe.handle_authn_request(_ctx(**req))[0] == "super"


def test_nonce_alone_is_enough(ext):
    req = {k: v for k, v in REQ.items() if not k.startswith("code_challenge")}
    req["nonce"] = "n-1"
    fe = _done_frontend(ext)
    _complete(fe, req)
    assert fe.handle_authn_request(_ctx(**req)).status == "400 Bad Request"


def test_redis_down_fails_open(ext):
    fe = _done_frontend(ext, store=_FakeRedis(fail=True))
    assert _complete(fe, REQ).status == "303 See Other"
    assert fe.handle_authn_request(_ctx(**REQ))[0] == "super"


def test_no_store_configured_skips_check(ext):
    fe = _frontend(ext)  # niente db_uri nei test esistenti
    assert _complete(fe, REQ).status == "303 See Other"
    assert fe.handle_authn_request(_ctx(**REQ))[0] == "super"


@pytest.mark.parametrize("client_id,redirect_uri,expected", [
    ("__spid_verifica__", "https://sso.example.it/verifica/callback", "https://sso.example.it/verifica"),
    ("__admin_test__", "https://sso.example.it/admin/test-client/callback", "https://sso.example.it/admin/test-client"),
    ("app-profile", "https://b.example.it:8443/x", "https://b.example.it:8443/"),
    ("app-min", "https://evil.example/cb", None),          # redirect_uri non registrata
    ("unknown", "https://app.example.it/cb", None),        # client sconosciuto
])
def test_back_to_app_only_for_registered_redirect_uri(ext, client_id, redirect_uri, expected):
    clients = dict(CLIENTS)
    clients["__spid_verifica__"] = {"redirect_uris": ["https://sso.example.it/verifica/callback"]}
    clients["__admin_test__"] = {"redirect_uris": ["https://sso.example.it/admin/test-client/callback"]}
    fe = _done_frontend(ext, clients=clients)
    req = dict(REQ, client_id=client_id, redirect_uri=redirect_uri)
    _complete(fe, req)
    assert fe.handle_authn_request(_ctx(**req)).status == "400 Bad Request"
    assert _RENDERED[-1]["cancel_url"] == expected
