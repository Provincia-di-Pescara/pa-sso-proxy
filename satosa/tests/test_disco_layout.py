"""Layout della discovery: pila di pulsanti su mobile, segmenti su desktop.

Parsing statico di disco.html / sso.css. Host: file del repo; container:
/satosa_proxy/static/. Skip se assenti.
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

METHODS = ("spid", "cie", "itwallet", "eidas")


@pytest.fixture(scope="module")
def html():
    return (_DIR / "disco.html").read_text(encoding="utf-8")


def _panel(html, name):
    start = html.index(f'id="panel-{name}"')
    nxt = [html.find(f'id="panel-{m}"', start + 1) for m in METHODS]
    nxt = [i for i in nxt if i > start]
    end = min(nxt) if nxt else html.index("</main>")
    return html[start:end]


def _open_tag(html, name):
    m = re.search(rf'<div[^>]*id="panel-{name}"[^>]*>', html, re.S)
    assert m, f"panel-{name} assente"
    return m.group(0)


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_button_and_info(html, name):
    block = _panel(html, name)
    assert 'class="mth-btn' in block
    assert f'aria-controls="info-{name}"' in block
    assert f'id="info-{name}"' in block
    assert re.search(rf'<div[^>]*id="info-{name}"[^>]*\bhidden\b', block), "info non nascosta di default"


def test_optional_panels_hidden_until_enabled(html):
    for name in ("cie", "itwallet", "eidas"):
        assert re.search(r"\bhidden\b", _open_tag(html, name).split(f"panel-{name}", 1)[1])
    assert not re.search(r"\bhidden\b", _open_tag(html, "spid").split("panel-spid", 1)[1])


def test_no_old_tab_only_markup(html):
    assert 'onclick="ssoToggleSpidList()"' not in html
    assert 'class="cie-panel"' not in html


def test_sync_tabs_hides_bar_with_single_method():
    html = (_DIR / "sso" / "disco.js").read_text(encoding="utf-8")
    m = re.search(r"function ssoSyncTabs\(\)\s*\{(.*?)\n\}", html, re.S)
    assert m, "ssoSyncTabs assente"
    assert "< 2" in m.group(1)


def test_css_breakpoint():
    css = (_DIR / "sso" / "sso.css").read_text(encoding="utf-8")
    assert "@media (min-width: 768px)" in css
    assert ".mth-btn" in css


def test_logic_in_external_js(html):
    # logica fuori dall'HTML: niente <script> inline con codice
    assert '<script src="/static/sso/idp-logos.js"></script>' in html
    assert '<script src="/static/sso/disco.js"></script>' in html
    assert not re.search(r"<script>\s*\S", html, re.IGNORECASE)
    assert (_DIR / "sso" / "disco.js").is_file()
