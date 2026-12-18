"""Layout della discovery: tessere di metodo, pannello unico, animazioni.

Parsing statico di disco.html / sso/disco.js / sso/disco.css. Host: file del repo;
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

METHODS = ("spid", "cie", "itwallet", "eidas")


@pytest.fixture(scope="module")
def html():
    return (_DIR / "disco.html").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def js():
    return (_DIR / "sso" / "disco.js").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def css():
    return (_DIR / "sso" / "disco.css").read_text(encoding="utf-8")


def _tile(html, name):
    m = re.search(rf'<(button|a)[^>]*id="tile-{name}"[^>]*>', html, re.S)
    assert m, f"tile-{name} assente"
    return m


def _rule(css, selector):
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert m, f"regola {selector} assente"
    return m.group(1)


def test_logic_in_external_js(html):
    # logica fuori dall'HTML: niente <script> inline con codice
    assert '<script src="/static/sso/idp-logos.js"></script>' in html
    assert '<script src="/static/sso/disco.js"></script>' in html
    assert not re.search(r"<script>\s*\S", html, re.IGNORECASE)
    assert '<link rel="stylesheet" href="/static/sso/disco.css">' in html


def test_tiles_for_all_methods(html):
    assert _tile(html, "spid").group(1) == "button"
    for name in METHODS[1:]:
        m = _tile(html, name)
        assert m.group(1) == "a"
        assert re.search(r"\bhidden\b", m.group(0)), f"tile-{name} visibile prima di ssoEnable"
        assert f'data-method="{name}"' in m.group(0)
    assert 'id="mtiles"' in html and 'id="help-open"' in html


def test_no_old_markup(html, js, css):
    src = html + js + css
    for old in ("sso-tabs", 'role="tab"', "mth-more", "spid-toggle", "cdn.jsdelivr.net"):
        assert old not in src, old


def test_compose_once_with_timeout(js):
    assert "function ssoComposeMethods(" in js
    assert "1500" in js
    assert "function ssoEnable(name, url)" in js


def test_css_breakpoint_and_reduced_motion(css):
    assert "@media (min-width: 768px)" in css
    assert "prefers-reduced-motion: reduce" in css


def test_tiles_do_not_move_on_entry(css):
    rule = _rule(css, ".is-ready .mtile")
    assert "clip-path" in rule
    assert "translate" not in rule


def test_shared_css_keeps_other_pages_classes():
    # sso.css resta il CSS di errore/QR: le classi della sola disco stanno in disco.css
    shared = (_DIR / "sso" / "sso.css").read_text(encoding="utf-8")
    for gone in (".mth", ".idp-", ".sso-tab", ".trust"):
        assert gone not in shared, gone
    for kept in (".sso-card", ".btn-primary", ".sso-lang", ".sso-err-icon", ".sr-only"):
        assert kept in shared, kept


def test_panel_dialog(html, js, css):
    panel = re.search(r'<div[^>]*id="sso-panel"[^>]*>', html)
    assert panel, "sso-panel assente"
    assert 'role="dialog"' in panel.group(0) and 'aria-modal="true"' in panel.group(0)
    assert 'id="sso-scrim"' in html and 'id="sso-live"' in html
    for fn in ("function ssoPanelOpen(", "function ssoPanelClose(", "history.pushState",
               "popstate", "function ssoElastic("):
        assert fn in js, fn
    assert "translate" in js  # l'elastico usa la proprietà translate, non transform
    assert "clip-path" in _rule(css, ".sso-panel")


def _fn(js, name):
    m = re.search(rf"function {name}\(.*?\n\}}\n", js, re.S)
    assert m, f"{name} assente"
    return m.group(0)


def test_spid_panel_rules(js):
    assert "function ssoGo(" in js and "pageshow" in js
    assert "SSO_GOING" in js
    # ordine casuale a ogni apertura (regola AgID), lista scaricata una volta sola
    assert "ssoShuffle(" in _fn(js, "ssoFillIdps")
    assert js.count("fetch('/static/js/spid-idps-default.json'") == 1
    # niente click sbagliati appena aperto il pannello
    assert re.search(r"SSO_TAP_GUARD\s*=\s*400", js)
    # logo sempre dal risolutore locale
    assert "ssoIdpLogo(" in js
    assert not re.search(r"\.src\s*=\s*idp\.logo_uri", js)


def test_scrim_ignores_double_click(js):
    # doppio click sulla tessera: il secondo click cade sulla scrim e non deve chiudere
    m = re.search(r"getElementById\('sso-scrim'\)\.addEventListener\('click', function\(\) \{(.*?)\}\);", js, re.S)
    assert m and "SSO_TAP_GUARD" in m.group(1)


def test_direct_methods_go_panel(js):
    assert "ssoPanelOpen('go'" in js
    assert "disco.go.loading" in js and "disco.go.redirect" in js
    body = _fn(js, "ssoOpenGo")
    assert "ssoGo(" in body  # si parte nello stesso click, senza aspettare l'animazione


def test_lang_listbox(html, js):
    assert 'aria-haspopup="listbox"' in html and 'role="listbox"' in html
    assert len(re.findall(r'role="option"', html)) == 5
    assert "sso-lang-select" not in html + js
    assert "function ssoSwapText(" in js


def test_test_idps_show_their_name(js):
    # Demo e Validator hanno lo stesso logo AgID: su /verifica vanno distinti col nome
    assert re.search(r"idp\.test\s*\?\s*null\s*:\s*ssoIdpLogo\(idp\)", _fn(js, "ssoFillIdps"))


def test_page_wheel_bounce(js):
    # rimbalzo anche sulla pagina con rotella/trackpad (sul tocco resta quello nativo)
    body = _fn(js, "ssoElasticPage")
    assert "addEventListener('wheel'" in body and "translate" in body
    assert "touchmove" not in body
    assert "ssoElasticPage()" in js


def test_go_waits_for_the_animation(js):
    # con un server veloce la pagina se ne andava prima che il pannello crescesse
    assert re.search(r"SSO_GO_HOLD\s*=\s*450", js)
    assert re.search(r"SSO_IDP_HOLD\s*=\s*300", js)
    assert "SSO_GO_HOLD" in _fn(js, "ssoOpenGo")
    assert "SSO_IDP_HOLD" in js.split("function ssoOpenSpid(")[1].split("\n}\n")[0]
    assert "setTimeout" in _fn(js, "ssoGo")


def test_closing_panel_cancels_pending_navigation(js):
    # I-1: chiudere il pannello durante l'attesa annulla la partenza e rende la pagina usabile
    assert "SSO_GO_TIMER" in _fn(js, "ssoGo")
    reset = _fn(js, "ssoResetGo")
    assert "clearTimeout(SSO_GO_TIMER)" in reset and "SSO_GOING = false" in reset
    assert "ssoResetGo()" in _fn(js, "ssoPanelClose")


def test_old_browsers_supported(js, css):
    # I-2: replaceChildren manca su iOS < 14; dvh manca su Safari < 15.4
    assert "replaceChildren" not in js
    for m in re.finditer(r"max-height:\s*(\d+)dvh", css):
        before = css[:m.start()].rsplit("{", 1)[1]
        assert f"max-height: {m.group(1)}vh" in before, m.group(0)


def test_autofocus_only_if_visible(js):
    # I-3: il campo di ricerca nascosto non prende il focus
    assert "offsetParent" in _fn(js, "ssoPanelFocus")


def test_late_eid_config_recomposes_if_untouched(js):
    # I-4: JSON arrivato dopo il timeout = ricomposizione, se nessuno ha ancora toccato le tessere
    assert "SSO_TOUCHED" in _fn(js, "ssoComposeMethods")


def test_navigation_does_not_depend_on_animation_frames(js):
    # rAF si ferma in schede/finestre non disegnate: la partenza non deve dipenderne
    assert "requestAnimationFrame" not in _fn(js, "ssoGo")


def test_empty_provider_list_shows_message(js):
    # M-1: lista vuota dopo il filtro = messaggio, mai pannello vuoto
    fill = _fn(js, "ssoFillIdps")
    assert "!items.length" in fill and "disco.spid.no_providers" in fill


def test_reduced_motion_close_is_immediate(js):
    # M-2: con movimento ridotto niente riquadro bianco per 480 ms
    assert re.search(r"SSO_REDUCED\.matches\s*\?\s*0\s*:\s*480", _fn(js, "ssoPanelClose"))


def test_elastic_respects_reduced_motion_and_edge(js):
    # M-3: niente elastico con movimento ridotto; tocco misurato dal bordo
    el = _fn(js, "ssoElastic")
    assert "SSO_REDUCED.matches" in el
    assert "edge" in el


def test_page_wheel_listener_is_passive(js):
    # M-4: listener sulla finestra passivo, lo scroll della pagina resta sul compositor
    page = _fn(js, "ssoElasticPage")
    assert "passive: true" in page and "preventDefault" not in page


def test_stale_panel_entry_on_fresh_load_is_replaced(js):
    # M-5: su caricamento nuovo niente history.back() (ricaricherebbe la pagina)
    drop = _fn(js, "ssoDropPanelEntry")
    assert "replaceState" in drop and "persisted" in drop
