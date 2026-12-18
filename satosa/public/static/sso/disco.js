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
