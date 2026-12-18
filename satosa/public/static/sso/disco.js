/* ============================================================
   SSO Disco Page — Logic
   ============================================================ */

/* i18n — stessa precedenza del server (backends/i18n.py):
   cookie sso_lang → ?lang= (ui_locales del client, aggiunto da disco_query)
   → navigator.languages → it */
var SSO_LANGS = ['it', 'en', 'fr', 'de', 'es'];
var SSO_DICT = {};
var SSO_ENTE_NAME = '';

function ssoNormLang(tag) {
  if (!tag) return null;
  var p = String(tag).replace('_', '-').split('-')[0].toLowerCase();
  return SSO_LANGS.indexOf(p) >= 0 ? p : null;
}

function ssoCookieLang() {
  var m = document.cookie.match(/(?:^|;\s*)sso_lang=([^;]*)/);
  if (!m) return null;
  try { return ssoNormLang(decodeURIComponent(m[1])); } catch (e) { return null; }
}

function ssoResolveLang() {
  var l = ssoCookieLang() || ssoNormLang(new URLSearchParams(window.location.search).get('lang'));
  if (l) return l;
  var prefs = navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language];
  for (var i = 0; i < prefs.length; i++) {
    l = ssoNormLang(prefs[i]);
    if (l) return l;
  }
  return 'it';
}

var SSO_LANG = ssoResolveLang();

function t(key, fallback) {
  return SSO_DICT[key] || fallback || key;
}

function ssoApplyI18n() {
  document.documentElement.lang = SSO_LANG;
  document.querySelectorAll('[data-i18n]').forEach(function(el) {
    var v = SSO_DICT[el.getAttribute('data-i18n')];
    if (v) el.textContent = v;
  });
  document.querySelectorAll('[data-i18n-html]').forEach(function(el) {
    var v = SSO_DICT[el.getAttribute('data-i18n-html')];
    if (v) el.innerHTML = v;  /* catalogo statico del proxy, non input utente */
  });
  document.querySelectorAll('[data-i18n-attr]').forEach(function(el) {
    var parts = el.getAttribute('data-i18n-attr').split(':');
    var v = SSO_DICT[parts[1]];
    if (v) el.setAttribute(parts[0], v);
  });
  if (SSO_ENTE_NAME) {
    var n = document.getElementById('ente-name');
    if (n) n.textContent = SSO_ENTE_NAME;
  }
  var sel = document.getElementById('sso-lang-select');
  if (sel) sel.value = SSO_LANG;
}

function ssoLoadLang(lang) {
  return fetch('/static/i18n/' + lang + '.json')
    .then(function(r) { return r.json(); })
    .then(function(d) { SSO_LANG = lang; SSO_DICT = d || {}; ssoApplyI18n(); })
    .catch(function() { ssoApplyI18n(); });
}

function ssoSetLang(lang) {
  lang = ssoNormLang(lang);
  if (!lang) return;
  document.cookie = 'sso_lang=' + lang + '; Path=/; Max-Age=31536000; SameSite=Lax; Secure';
  ssoLoadLang(lang);
}

document.addEventListener('DOMContentLoaded', function() {
  document.body.classList.add('is-in');  /* rivelazione di ingresso */
  var sel = document.getElementById('sso-lang-select');
  if (sel) {
    sel.value = SSO_LANG;
    sel.addEventListener('change', function() { ssoSetLang(sel.value); });
  }
  ssoLoadLang(SSO_LANG);
});

var DISCO_EP = '/spidSaml2/disco';

/* Flusso persona giuridica (scope legal_entity): il backend SPID aggiunge
   legal_entity=1 all'URL della discovery. Solo SPID: CIE ed eIDAS non possono
   restituire i claim aziendali (e i backend rifiutano comunque la richiesta). */
var LEGAL_ENTITY = new URLSearchParams(window.location.search).get('legal_entity') === '1';
if (LEGAL_ENTITY) {
  document.addEventListener('DOMContentLoaded', function() {
    var note = document.getElementById('legal-entity-note');
    if (note) note.hidden = false;
  });
}

/* IdP di test (demo, validator AgID): solo dalla pagina /verifica. Il backend
   SPID aggiunge verifica=1 all'URL della discovery per il client di /verifica
   e rifiuta comunque gli IdP di test chiesti da altri client. */
var VERIFICA = new URLSearchParams(window.location.search).get('verifica') === '1';

/* Metodi: tessere alla pari. SPID sempre; gli altri solo se eid-<lang>.json ha il
   login_url (ssoEnable). La griglia si compone UNA volta (ssoComposeMethods), dopo il
   JSON o dopo SSO_COMPOSE_TIMEOUT: le tessere non si riorganizzano sotto il dito. */
var SSO_COMPOSE_TIMEOUT = 1500;
var SSO_COMPOSED = false;

/* Metodo abilitato da eid-<lang>.json: tessera, logo istituzionale e URL di login */
function ssoEnable(name, url) {
  var tile = document.getElementById('tile-' + name);
  if (tile) { tile.hidden = false; tile.href = url; }
  document.querySelectorAll('.trust [data-for="' + name + '"]').forEach(function(el) { el.hidden = false; });
}

function ssoVisibleTiles() {
  return Array.prototype.filter.call(document.querySelectorAll('#mtiles .mtile'), function(t) {
    return !t.hidden;
  });
}

/* data = contenuto di eid-<lang>.json, oppure null (timeout/errore: solo SPID) */
function ssoComposeMethods(data) {
  if (SSO_COMPOSED) return;
  SSO_COMPOSED = true;
  var d = data && data.digital_id;
  if (d) {
    var cie = d.cie;
    if (!LEGAL_ENTITY && cie && cie.login_url && cie.login_url !== '#') {
      ssoEnable('cie', cie.login_url);
    }
    /* IT-Wallet: in modalita test solo da /verifica o client con IdP di test */
    var itw = d.itwallet;
    if (itw && itw.login_url && !LEGAL_ENTITY && (!itw.test_only || VERIFICA)) {
      ssoEnable('itwallet', itw.login_url);
    }
    var eidas = d.eidas;
    if (!LEGAL_ENTITY && eidas && eidas.login_url) {
      ssoEnable('eidas', eidas.login_url);
    }
  }
  var tiles = ssoVisibleTiles();
  var box = document.getElementById('mtiles');
  tiles.forEach(function(t, i) {
    t.classList.toggle('mtile--wide', tiles.length === 1 || (tiles.length === 3 && i === 2));
    t.style.setProperty('--i', i);
  });
  if (box) {
    box.setAttribute('data-count', String(tiles.length));
    box.style.setProperty('--n', tiles.length);
    box.classList.add('is-ready');
  }
  var help = document.getElementById('mhelp');
  if (help) help.hidden = tiles.length < 2;
}

setTimeout(function() { ssoComposeMethods(null); }, SSO_COMPOSE_TIMEOUT);

/* Fisher-Yates shuffle */
function ssoShuffle(arr) {
  for (var i = arr.length - 1; i > 0; i--) {
    var j = Math.floor(Math.random() * (i + 1));
    var t = arr[i]; arr[i] = arr[j]; arr[j] = t;
  }
  return arr;
}

/* Load SPID IdPs */
var _idpsLoaded = false;
function ssoLoadIdps() {
  if (_idpsLoaded) return;
  _idpsLoaded = true;
  var container = document.getElementById('spid-idp-list');

  fetch('/static/js/spid-idps-default.json')
    .then(function(r) { return r.json(); })
    .then(function(idps) {
      if (!container || !Array.isArray(idps)) return;
      idps = idps.filter(function(idp) { return VERIFICA || !idp.test; });
      ssoShuffle(idps);
      idps.forEach(function(idp) {
        var href = DISCO_EP
          + '?entityID=' + encodeURIComponent(idp.entity_id)
          + '&return=' + encodeURIComponent(DISCO_EP);

        var a = document.createElement('a');
        a.className = 'idp-tile idp-tile--logo-only';
        a.href = href;
        a.title = idp.organization_name;

        if (idp.logo_uri) {
          var img = document.createElement('img');
          img.className = 'idp-logo';
          img.src = idp.logo_uri;
          img.alt = idp.organization_name;
          img.onerror = function() { this.replaceWith(ssoMakeDot()); };
          a.appendChild(img);
        } else {
          a.appendChild(ssoMakeDot());
        }

        container.appendChild(a);
      });
    })
    .catch(function() {
      if (container) {
        var p = document.createElement('p');
        p.style.cssText = 'padding:12px;font-size:.875rem;color:var(--fg-3)';
        p.textContent = t('disco.spid.no_providers', 'Nessun provider disponibile al momento.');
        container.replaceChildren(p);
      }
    });
}

function ssoMakeDot() {
  var span = document.createElement('span');
  span.style.cssText = 'width:9px;height:9px;border-radius:50%;'
    + 'background:var(--bi-primary);flex:0 0 auto;display:inline-block';
  return span;
}

/* eid-<lang>.json: logo, nome ente, metodi abilitati, link del footer */
(function() {
  fetch('/static/locales/eid-' + SSO_LANG + '.json')
    .then(function(r) { return r.json(); })
    .then(function(data) {

      /* Favicon */
      var version = data && data.version;
      if (version) {
        var vEl = document.getElementById('software-version');
        if (vEl) {
          vEl.textContent = version.startsWith('v') ? version : 'v' + version;
        }
      }

      var faviconUrl = data && data.header && data.header.favicon_url;
      if (faviconUrl) {
        var fav = document.getElementById('page-favicon');
        if (fav) { fav.href = faviconUrl; fav.type = ''; }
      }

      /* Ente logo */
      var logoUrl = data && data.header && data.header.logo_url;
      if (logoUrl) {
        var img = document.getElementById('ente-logo');
        var svg = document.getElementById('ente-crest-svg');
        if (img) { img.src = logoUrl; img.style.display = ''; }
        if (svg) svg.style.display = 'none';
      }

      /* Ente name */
      var regionName = data && data.header && data.header.region_name;
      if (regionName) {
        var nameEl = document.getElementById('ente-name');
        SSO_ENTE_NAME = regionName;
        if (nameEl) nameEl.textContent = regionName;
      }

      ssoComposeMethods(data);

      /* Footer links */
      var f = data && data.footer;
      if (f) {
        _foot('foot-privacy', f.privacy_policy_url);
        _foot('foot-legal',   f.legal_notice_url);
        _foot('foot-access',  f.accessibility_url);
        _foot('foot-support', f.support_url);
      }
    })
    .catch(function() { ssoComposeMethods(null); });

  function _foot(id, url) {
    if (!url) return;
    var el = document.getElementById(id);
    if (!el) return;
    el.href = url;
    el.style.display = '';
  }
})();

/* ============================================================
   Pannello unico: cresce dalla tessera toccata (morph con clip-path),
   pannello dal basso su mobile, finestra centrata su desktop.
   ============================================================ */
var SSO_PANEL = { open: false, kind: null, from: null, seq: 0 };
var SSO_DESKTOP = window.matchMedia('(min-width: 768px)');

function ssoPanelEl() { return document.getElementById('sso-panel'); }

/* clip-path dal rettangolo della tessera; se la tessera sta fuori dal pannello
   in verticale, --sy sposta il pannello su di lei. cur = --sy attuale. */
function ssoPanelPrep(panel, tile, cur) {
  var p = panel.getBoundingClientRect(), r = tile.getBoundingClientRect();
  var top = p.top - (cur || 0), bot = p.bottom - (cur || 0);
  var sh = r.top < top ? r.top - top : (r.bottom > bot ? r.bottom - bot : 0);
  var v = [r.top - (top + sh), p.right - r.right, (bot + sh) - r.bottom, r.left - p.left];
  ['--ct', '--cr', '--cb', '--cl'].forEach(function(k, i) {
    panel.style.setProperty(k, Math.max(0, v[i]) + 'px');
  });
  panel.style.setProperty('--sy', sh + 'px');
}

/* Intestazione: titolo, sottotitolo, icona (classe .mtile-ico--<metodo>) */
function ssoPanelHead(title, sub, icoSrc, icoMethod) {
  document.getElementById('sso-panel-title').textContent = title || '';
  document.getElementById('sso-panel-sub').textContent = sub || '';
  var ico = document.getElementById('sso-panel-ico');
  ico.replaceChildren();
  ico.className = 'sso-panel-ico';
  if (icoSrc) {
    ico.className = 'sso-panel-ico mtile-ico mtile-ico--' + (icoMethod || 'spid');
    var img = document.createElement('img');
    img.src = icoSrc; img.alt = '';
    ico.appendChild(img);
  }
}

function ssoPanelOpen(kind, fromEl, fill) {
  var panel = ssoPanelEl(), scrim = document.getElementById('sso-scrim');
  var page = document.querySelector('.sso'), body = document.getElementById('sso-panel-body');
  if (!panel || !fromEl) return;
  /* cambio di pannello: la voce di cronologia resta quella già aggiunta */
  if (SSO_PANEL.open) ssoPanelClose({ instant: true, fromHistory: true });
  SSO_PANEL.seq++;
  SSO_PANEL.open = true; SSO_PANEL.kind = kind; SSO_PANEL.from = fromEl;
  panel.setAttribute('data-kind', kind);
  body.replaceChildren();
  body.scrollTop = 0;
  if (fill) fill(body);
  panel.hidden = false; scrim.hidden = false;

  /* la pagina arretra verso l'alto della parte visibile */
  document.documentElement.style.setProperty('--stage-oy', (window.scrollY || 0) + 'px');
  panel.style.transition = 'none';
  panel.classList.remove('is-open');
  panel.classList.add('is-morph');
  panel.style.setProperty('--sy', '0px');
  ssoPanelPrep(panel, fromEl, 0);
  void panel.offsetWidth;
  panel.style.transition = '';

  fromEl.classList.add('is-ghost');
  if (page) page.inert = true;
  document.body.classList.add('is-staged');
  document.documentElement.classList.add('is-locked');
  panel.classList.add('is-open');
  panel.style.setProperty('--sy', '0px');

  if (!(history.state && history.state.ssoPanel)) {
    try { history.pushState({ ssoPanel: 1 }, ''); } catch (e) { /* sandbox */ }
  }
  ssoElastic(body);
  var seq = SSO_PANEL.seq;
  setTimeout(function() {
    if (seq !== SSO_PANEL.seq || !SSO_PANEL.open) return;
    var f = (SSO_DESKTOP.matches && panel.querySelector('[data-autofocus]')) || panel.querySelector('.sso-panel-x');
    if (f) f.focus({ preventScroll: true });
  }, 60);
}

/* opts.instant: senza animazione; opts.fromHistory: chiamata da popstate */
function ssoPanelClose(opts) {
  opts = opts || {};
  if (!SSO_PANEL.open) return;
  var panel = ssoPanelEl(), scrim = document.getElementById('sso-scrim');
  var page = document.querySelector('.sso'), from = SSO_PANEL.from;
  SSO_PANEL.open = false;
  var seq = ++SSO_PANEL.seq;
  if (!opts.fromHistory && history.state && history.state.ssoPanel) {
    try { history.back(); } catch (e) { /* sandbox */ }
  }
  function done() {
    panel.classList.remove('is-morph', 'is-open', 'is-drag');
    panel.hidden = true; scrim.hidden = true;
    if (page) page.inert = false;
    if (from) from.classList.remove('is-ghost');
  }
  if (opts.instant) {
    document.body.classList.remove('is-staged');
    document.documentElement.classList.remove('is-locked');
    done();
    return;
  }
  /* misura la tessera a pagina NON arretrata */
  var cur = parseFloat(panel.style.getPropertyValue('--sy')) || 0;
  if (from && page) {
    page.style.transition = 'none';
    document.body.classList.remove('is-staged');
    ssoPanelPrep(panel, from, cur);
    document.body.classList.add('is-staged');
    void page.offsetWidth;
    page.style.transition = '';
  }
  panel.classList.remove('is-open', 'is-drag');
  document.body.classList.remove('is-staged');
  document.documentElement.classList.remove('is-locked');
  setTimeout(function() {
    if (seq !== SSO_PANEL.seq) return;
    done();
    if (from) from.focus({ preventScroll: true });
  }, 480);
}

/* Elastico oltre il bordo per gli scroll interni (il bounce della pagina resta nativo).
   Usa la proprietà translate: le animazioni d'ingresso tengono transform. */
function ssoElastic(sc) {
  if (!sc || sc._ssoElastic) return;
  sc._ssoElastic = true;
  var off = 0, acc = 0, timer = null, ty = null;
  function rub(d) { return (d < 0 ? -1 : 1) * Math.pow(Math.abs(d), 0.7) * 1.6; }
  function apply(v, anim) {
    Array.prototype.forEach.call(sc.children, function(k) {
      k.style.transition = anim ? 'translate .6s cubic-bezier(.34,1.45,.64,1)' : 'none';
      k.style.translate = v ? '0 ' + v + 'px' : '';
    });
  }
  function release() { acc = 0; off = 0; apply(0, true); }
  function atTop() { return sc.scrollTop <= 0; }
  function atBot() { return sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 1; }
  sc.addEventListener('wheel', function(e) {
    if ((e.deltaY < 0 && atTop()) || (e.deltaY > 0 && atBot())) {
      e.preventDefault();
      acc = Math.max(-220, Math.min(220, acc - e.deltaY * 0.5));
      off = rub(acc); apply(off);
      clearTimeout(timer); timer = setTimeout(release, 110);
    }
  }, { passive: false });
  sc.addEventListener('touchstart', function(e) { ty = e.touches[0].clientY; }, { passive: true });
  sc.addEventListener('touchmove', function(e) {
    if (ty === null) return;
    var d = e.touches[0].clientY - ty;
    if ((d > 0 && atTop()) || (d < 0 && atBot())) {
      if (e.cancelable) e.preventDefault();
      off = rub(d); apply(off);
    }
  }, { passive: false });
  sc.addEventListener('touchend', function() { ty = null; if (off) release(); });
}

/* Trascinamento della maniglia (mobile): oltre 110 px chiude, verso l'alto elastico */
function ssoPanelDrag(panel) {
  var grab = panel.querySelector('.sso-panel-grab');
  if (!grab) return;
  var y0 = null;
  grab.addEventListener('pointerdown', function(e) {
    if (!SSO_PANEL.open) return;
    y0 = e.clientY; panel.classList.add('is-drag');
    grab.setPointerCapture(e.pointerId);
  });
  grab.addEventListener('pointermove', function(e) {
    if (y0 === null) return;
    var d = e.clientY - y0;
    if (d < 0) d = -Math.pow(-d, 0.6) * 1.4;
    panel.style.setProperty('--sy', d + 'px');
  });
  function end(e) {
    if (y0 === null) return;
    var d = e.clientY - y0; y0 = null;
    panel.classList.remove('is-drag');
    if (d > 110) { ssoPanelClose(); return; }
    panel.style.transition = 'transform .55s cubic-bezier(.34,1.4,.64,1), clip-path .5s';
    setTimeout(function() { panel.style.transition = ''; }, 560);
    panel.style.setProperty('--sy', '0px');
  }
  grab.addEventListener('pointerup', end);
  grab.addEventListener('pointercancel', end);
}

/* Pannello di aiuto: un blocco per ogni metodo visibile */
function ssoOpenHelp(fromEl) {
  ssoPanelHead(t('disco.help.title', 'Quale identità digitale?'), t('disco.help.subtitle', 'Tutte valgono allo stesso modo'));
  ssoPanelOpen('help', fromEl, function(body) {
    ssoVisibleTiles().forEach(function(tile) {
      var src = document.querySelector('#help-src .mdesc[data-for="' + tile.getAttribute('data-method') + '"]');
      if (src) body.appendChild(src.cloneNode(true));
    });
  });
}

window.addEventListener('popstate', function() {
  if (SSO_PANEL.open) ssoPanelClose({ fromHistory: true });
});

document.addEventListener('keydown', function(e) {
  if (!SSO_PANEL.open) return;
  var panel = ssoPanelEl();
  if (e.key === 'Escape') { e.preventDefault(); ssoPanelClose(); return; }
  if (e.key !== 'Tab') return;
  var f = Array.prototype.filter.call(
    panel.querySelectorAll('a[href], button:not([disabled]), input, [tabindex="0"]'),
    function(x) { return !x.hidden && x.offsetParent !== null; });
  if (!f.length) return;
  var a = f[0], z = f[f.length - 1];
  if (!panel.contains(document.activeElement)) { e.preventDefault(); a.focus(); return; }
  if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); }
  else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
});

document.addEventListener('DOMContentLoaded', function() {
  /* ricarica con la voce del pannello ancora in cronologia: il pannello è chiuso */
  if (history.state && history.state.ssoPanel) {
    try { history.replaceState(null, ''); } catch (e) { /* sandbox */ }
  }
  var panel = ssoPanelEl();
  if (!panel) return;
  panel.querySelector('.sso-panel-x').addEventListener('click', function() { ssoPanelClose(); });
  document.getElementById('sso-scrim').addEventListener('click', function() { ssoPanelClose(); });
  ssoPanelDrag(panel);
  var help = document.getElementById('help-open');
  if (help) help.addEventListener('click', function() { ssoOpenHelp(help); });
});
