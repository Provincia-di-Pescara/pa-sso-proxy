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

/* Metodi: su mobile (<768px) tutti i pannelli abilitati sono in pila; su desktop
   i segmenti mostrano solo il pannello scelto (classe is-unselected sugli altri). */
function ssoVisibleTabs() {
  return Array.prototype.filter.call(document.querySelectorAll('.sso-tab'), function(t) {
    return t.style.display !== 'none';
  });
}

function ssoTab(name) {
  document.querySelectorAll('.sso-tab').forEach(function(t) {
    var on = t.getAttribute('data-method') === name;
    t.classList.toggle('sso-tab--active', on);
    t.setAttribute('aria-selected', on ? 'true' : 'false');
    t.tabIndex = on ? 0 : -1;
  });
  document.querySelectorAll('.mth').forEach(function(p) {
    p.classList.toggle('is-unselected', p.id !== 'panel-' + name);
  });
  document.querySelectorAll('.trust [data-for]').forEach(function(el) {
    el.classList.toggle('is-sel', el.getAttribute('data-for') === name);
  });
}

/* Metodo abilitato da eid-<lang>.json: segmento, pannello, logo e URL di login */
function ssoEnable(name, url) {
  var tab = document.getElementById('tab-' + name);
  var panel = document.getElementById('panel-' + name);
  var btn = document.getElementById(name + '-login-btn');
  if (tab) tab.style.display = '';
  if (panel) panel.hidden = false;
  if (btn) btn.href = url;
  document.querySelectorAll('.trust [data-for="' + name + '"]').forEach(function(el) { el.hidden = false; });
}

/* Con un solo metodo la barra a segmenti non serve; il segmento scelto deve essere visibile */
function ssoSyncTabs() {
  var tabs = ssoVisibleTabs();
  var bar = document.querySelector('.sso-tabs');
  if (bar) bar.hidden = tabs.length < 2;
  var cur = document.querySelector('.sso-tab--active');
  if (!cur || tabs.indexOf(cur) < 0) cur = tabs[0];
  if (cur) ssoTab(cur.getAttribute('data-method'));
}

document.addEventListener('DOMContentLoaded', function() {
  document.querySelectorAll('.sso-tab').forEach(function(t) {
    t.addEventListener('click', function() { ssoTab(t.getAttribute('data-method')); });
  });
  /* frecce tra i segmenti (tablist ARIA, roving tabindex) */
  var bar = document.querySelector('.sso-tabs');
  if (bar) bar.addEventListener('keydown', function(e) {
    var tabs = ssoVisibleTabs();
    var i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    var j = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[e.key];
    if (j === undefined) return;
    e.preventDefault();
    var next = tabs[(j + tabs.length) % tabs.length];
    ssoTab(next.getAttribute('data-method'));
    next.focus();
  });
  /* "Cos'è …?" (solo mobile: su desktop la descrizione è sempre visibile) */
  document.querySelectorAll('.mth-more').forEach(function(b) {
    b.addEventListener('click', function() {
      var info = document.getElementById(b.getAttribute('aria-controls'));
      var open = b.getAttribute('aria-expanded') === 'true';
      b.setAttribute('aria-expanded', open ? 'false' : 'true');
      if (info) info.hidden = open;
    });
  });
  var spid = document.getElementById('spid-toggle');
  if (spid) spid.addEventListener('click', ssoToggleSpidList);
  ssoSyncTabs();
});

/* Toggle SPID IdP panel */
function ssoToggleSpidList() {
  var btn = document.getElementById('spid-toggle');
  var panel = document.getElementById('spid-idp-panel');
  if (!btn || !panel) return;
  var open = btn.getAttribute('aria-expanded') === 'true';
  btn.setAttribute('aria-expanded', open ? 'false' : 'true');
  panel.hidden = open;
  if (!open) {
    ssoLoadIdps();
  }
}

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

/* Load locale strings — configure logo, ente name, CIE tab, footer links */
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

      /* CIE tab — show only if login_url is configured */
      var cie = data && data.digital_id && data.digital_id.cie;
      if (!LEGAL_ENTITY && cie && cie.login_url && cie.login_url !== '#' && cie.login_url !== '') {
        ssoEnable('cie', cie.login_url);
      }

      /* eIDAS tab — show only if login_url is configured */
      var eidas = data && data.digital_id && data.digital_id.eidas;
      if (!LEGAL_ENTITY && eidas && eidas.login_url && eidas.login_url !== '') {
        ssoEnable('eidas', eidas.login_url);
      }

      /* IT-Wallet tab — login_url configurato; in modalita test solo da /verifica o client con IdP di test */
      var itw = data && data.digital_id && data.digital_id.itwallet;
      if (itw && itw.login_url && !LEGAL_ENTITY && (!itw.test_only || VERIFICA)) {
        ssoEnable('itwallet', itw.login_url);
      }

      ssoSyncTabs();

      /* Footer links */
      var f = data && data.footer;
      if (f) {
        _foot('foot-privacy', f.privacy_policy_url);
        _foot('foot-legal',   f.legal_notice_url);
        _foot('foot-access',  f.accessibility_url);
        _foot('foot-support', f.support_url);
      }
    })
    .catch(function() {});

  function _foot(id, url) {
    if (!url) return;
    var el = document.getElementById(id);
    if (!el) return;
    el.href = url;
    el.style.display = '';
  }
})();
