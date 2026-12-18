"""Loghi dei gestori SPID serviti dal proxy (niente jsDelivr dal browser del cittadino).

Parsing statico di sso/idp-logos.js e dei file in spid/idp/. Host: file del repo;
container: /satosa_proxy/static/. Skip se assenti.
"""
import re
from pathlib import Path

import pytest

_STATIC = [
    Path(__file__).resolve().parents[1] / "public" / "static",
    Path("/satosa_proxy/static"),
]
_DIR = next((p for p in _STATIC if (p / "disco.html").is_file()), None)

pytestmark = pytest.mark.skipif(_DIR is None, reason="disco.html non disponibile")


@pytest.fixture(scope="module")
def js():
    return (_DIR / "sso" / "idp-logos.js").read_text(encoding="utf-8")


def _files(js):
    m = re.search(r"SSO_IDP_LOGO_FILES\s*=\s*\[(.*?)\]", js, re.S)
    assert m, "SSO_IDP_LOGO_FILES assente"
    return re.findall(r"'([^']+)'", m.group(1))


def _entity_map(js):
    m = re.search(r"SSO_IDP_LOGO_BY_ENTITY\s*=\s*\{(.*?)\}", js, re.S)
    assert m, "SSO_IDP_LOGO_BY_ENTITY assente"
    return dict(re.findall(r"'([^']+)'\s*:\s*'([^']+)'", m.group(1)))


def test_logo_files_exist(js):
    files = _files(js)
    assert len(files) == 12
    for name in files:
        p = _DIR / "spid" / "idp" / name
        assert p.is_file() and p.stat().st_size > 0, name


def test_entity_map_points_to_known_files(js):
    files, emap = set(_files(js)), _entity_map(js)
    assert set(emap.values()) <= files
    assert emap["https://posteid.poste.it"] == "spid-idp-posteid.svg"
    assert emap["https://identity.sieltecloud.it"] == "spid-idp-sielteid.svg"


def test_logos_have_no_script():
    bad = re.compile(r"<script|javascript:|\son\w+\s*=", re.IGNORECASE)
    svgs = list((_DIR / "spid" / "idp").glob("*.svg"))
    assert svgs, "nessun logo in spid/idp"
    for svg in svgs:
        assert not bad.search(svg.read_text(encoding="utf-8")), svg.name


def test_license_present():
    # upstream: codice EUPL 1.2, loghi = marchi registrati dei gestori
    lic = (_DIR / "spid" / "idp" / "LICENSE-spid-sp-access-button.md").read_text(encoding="utf-8")
    assert "EUPL" in lic and "marchi registrati" in lic


def test_resolver_never_returns_external_url(js):
    assert "function ssoIdpLogo(" in js
    assert "https://cdn" not in js


def test_logos_have_no_external_references():
    # M-7: un SVG con href/url() esterno farebbe uscire l'IP del cittadino
    import re as _re
    d = Path(__file__).resolve().parents[1] / "public" / "static" / "spid" / "idp"
    if not d.is_dir():
        pytest.skip("sorgenti non montati (container)")
    for svg in d.glob("*.svg"):
        text = svg.read_text(encoding="utf-8")
        assert not _re.search(r"(?:href|src)\s*=\s*[\"']\s*(?:https?:)?//", text, _re.IGNORECASE), svg.name
        assert not _re.search(r"url\(\s*[\"']?\s*(?:https?:)?//", text, _re.IGNORECASE), svg.name
        assert "@import" not in text, svg.name


def test_idp_logos_cached_by_browser():
    # M-6: loghi con Expires (meno richieste per IP contro il limit_req "sso")
    ep_path = Path(__file__).resolve().parents[1] / "entrypoint.sh"
    if not ep_path.is_file():
        pytest.skip("sorgenti non montati (container)")
    ep = ep_path.read_text(encoding="utf-8")
    assert "--static-expires" in ep and "spid/idp" in ep
