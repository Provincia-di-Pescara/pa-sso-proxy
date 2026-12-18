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
  var lc = document.getElementById('sso-lang-lc');
  if (lc) lc.textContent = SSO_LANG.toUpperCase();
  document.querySelectorAll('#sso-lang-menu [role="option"]').forEach(function(li) {
    li.setAttribute('aria-selected', li.getAttribute('data-lang') === SSO_LANG ? 'true' : 'false');
  });
}

function ssoFetchLang(lang) {
  return fetch('/static/i18n/' + lang + '.json')
    .then(function(r) { if (!r.ok) throw new Error(r.status); return r.json(); });
}

/* Primo caricamento: testi applicati subito, senza dissolvenza */
function ssoLoadLang(lang) {
  return ssoFetchLang(lang)
    .then(function(d) { SSO_LANG = lang; SSO_DICT = d || {}; ssoApplyI18n(); })
    .catch(function() { ssoApplyI18n(); });
}

/* Cambio dei testi in dissolvenza incrociata: escono (opacità, blur 4px, 3 px),
   si sostituiscono, rientrano. Con movimento ridotto: sostituzione diretta. */
var SSO_REDUCED = window.matchMedia('(prefers-reduced-motion: reduce)');
function ssoSwapText(apply) {
  var page = document.querySelector('.sso');
  if (!page || SSO_REDUCED.matches) { apply(); return; }
  page.classList.add('is-swapping');
  setTimeout(function() {
    apply();
    requestAnimationFrame(function() { page.classList.remove('is-swapping'); });
  }, 170);
}

/* Scelta dalla tendina: stesso cookie del server (sso_lang) */
function ssoSetLang(lang) {
  lang = ssoNormLang(lang);
  if (!lang || lang === SSO_LANG) return;
  document.cookie = 'sso_lang=' + lang + '; Path=/; Max-Age=31536000; SameSite=Lax; Secure';
  ssoFetchLang(lang).then(function(d) {
    ssoSwapText(function() { SSO_LANG = lang; SSO_DICT = d || {}; ssoApplyI18n(); });
  }).catch(function() { /* catalogo assente: restano i testi attuali */ });
}

/* Menu lingua: listbox ARIA, frecce senza animazione (uso frequente = istantaneo) */
function ssoLangMenu() {
  var btn = document.getElementById('sso-lang-btn');
  var menu = document.getElementById('sso-lang-menu');
  if (!btn || !menu) return;
  var opts = Array.prototype.slice.call(menu.querySelectorAll('[role="option"]'));
  var hideTimer = null;
  function isOpen() { return btn.getAttribute('aria-expanded') === 'true'; }
  function open() {
    clearTimeout(hideTimer);
    menu.hidden = false;
    menu.classList.remove('is-open');
    void menu.offsetWidth;
    menu.classList.add('is-open');
    btn.setAttribute('aria-expanded', 'true');
    var cur = menu.querySelector('[aria-selected="true"]') || opts[0];
    setTimeout(function() { cur.focus({ preventScroll: true }); }, 30);
  }
  function close(focusBtn) {
    if (!isOpen()) return;
    menu.classList.remove('is-open');
    btn.setAttribute('aria-expanded', 'false');
    hideTimer = setTimeout(function() { menu.hidden = true; }, 220);
    if (focusBtn) btn.focus({ preventScroll: true });
  }
  function choose(li) {
    close(true);
    ssoSetLang(li.getAttribute('data-lang'));
  }
  btn.addEventListener('click', function() { isOpen() ? close(false) : open(); });
  btn.addEventListener('keydown', function(e) {
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !isOpen()) { e.preventDefault(); open(); }
  });
  menu.addEventListener('click', function(e) {
    var li = e.target.closest('[role="option"]');
    if (li) choose(li);
  });
  menu.addEventListener('keydown', function(e) {
    var i = opts.indexOf(document.activeElement);
    var j = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: opts.length - 1 }[e.key];
    if (j !== undefined) {
      e.preventDefault();
      opts[(j + opts.length) % opts.length].focus({ preventScroll: true });
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      if (i >= 0) choose(opts[i]);
    } else if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation(); close(true);
    } else if (e.key === 'Tab') {
      close(false);
    }
  });
  document.addEventListener('click', function(e) {
    if (isOpen() && !e.target.closest('.sso-lang')) close(false);
  });
}

document.addEventListener('DOMContentLoaded', function() {
  document.body.classList.add('is-in');  /* rivelazione di ingresso */
  ssoLangMenu();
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
var SSO_COMPOSED_DATA = false;  /* composizione fatta con il JSON (non per timeout) */
var SSO_TOUCHED = false;        /* l'utente ha già toccato/usato la pagina */
['pointerdown', 'keydown'].forEach(function(ev) {
  document.addEventListener(ev, function() { SSO_TOUCHED = true; }, true);
});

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
  /* JSON arrivato dopo il timeout (rete lenta): si ricompone una sola volta,
     ma solo se nessuno ha ancora toccato la pagina (niente tessere che si
     spostano sotto il dito, e CIE non sparisce per sempre su rete lenta). */
  if (SSO_COMPOSED && (!data || SSO_COMPOSED_DATA || SSO_TOUCHED)) return;
  SSO_COMPOSED = true;
  if (data) SSO_COMPOSED_DATA = true;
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

/* ============================================================
   Pannello SPID: gestori in ordine casuale a ogni apertura (regola AgID),
   lista scaricata una volta sola, loghi serviti dal proxy (ssoIdpLogo).
   ============================================================ */
var SSO_TAP_GUARD = 400;        /* ms senza click sulla griglia appena aperta */
var SSO_SEARCH_MIN = 8;         /* ricerca solo oltre questo numero di gestori */
var SSO_GOING = false;          /* una sola navigazione per pagina */
var SSO_GO_TIMER = null;
/* Attesa prima di partire, perché la conferma si veda anche con un server veloce:
   il pannello "Apertura in corso…" finisce di crescere (morph 450-500 ms), sul
   gestore SPID si vedono pulsazione e spunta. Il feedback parte subito al click. */
var SSO_GO_HOLD = 450;
var SSO_IDP_HOLD = 300;
var _ssoIdps = null;

function ssoGetIdps() {
  if (!_ssoIdps) {
    _ssoIdps = fetch('/static/js/spid-idps-default.json')
      .then(function(r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function(list) {
        if (!Array.isArray(list)) throw new Error('lista');
        return list.filter(function(idp) { return VERIFICA || !idp.test; });
      });
    _ssoIdps.catch(function() { _ssoIdps = null; });  /* riprova alla prossima apertura */
  }
  return _ssoIdps;
}

var SSO_CHECK_SVG = '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="#fff" stroke-width="3.5"'
  + ' stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12 5 5 9-10"/></svg>';

function ssoFeedbackBits(el) {
  var ck = document.createElement('span');
  ck.className = 'sso-ck';
  ck.innerHTML = SSO_CHECK_SVG;
  var bar = document.createElement('span');
  bar.className = 'sso-bar';
  el.appendChild(ck);
  el.appendChild(bar);
}

/* Riempie la griglia: rimescola, logo locale o nome, ingresso in dissolvenza */
function ssoFillIdps(body, list) {
  var grid = body.querySelector('.idps');
  var items = ssoShuffle(list.slice());
  grid.textContent = '';  /* niente Element.replace…: manca su iOS < 14 */
  items.forEach(function(idp, k) {
    var name = idp.organization_name || idp.entity_id;
    var a = document.createElement('a');
    a.className = 'idp';
    a.href = DISCO_EP + '?entityID=' + encodeURIComponent(idp.entity_id)
      + '&return=' + encodeURIComponent(DISCO_EP);
    a.setAttribute('aria-label', name);
    a.setAttribute('data-name', name.toLowerCase());
    a.style.setProperty('--k', k);
    var logo = idp.test ? null : ssoIdpLogo(idp);  /* Demo e Validator: stesso logo AgID, si mostra il nome */
    if (logo) {
      var img = document.createElement('img');
      img.src = logo; img.alt = '';
      img.onerror = function() {
        var s = document.createElement('span');
        s.className = 'idp-name'; s.textContent = name;
        this.replaceWith(s);
      };
      a.appendChild(img);
    } else {
      var s = document.createElement('span');
      s.className = 'idp-name'; s.textContent = name;
      a.appendChild(s);
    }
    ssoFeedbackBits(a);
    grid.appendChild(a);
  });
  grid.classList.remove('is-in', 'is-busy');
  void grid.offsetWidth;
  grid.classList.add('is-in', 'is-lock');
  setTimeout(function() { grid.classList.remove('is-lock'); }, SSO_TAP_GUARD);

  var search = body.querySelector('.idp-search');
  var input = search.querySelector('input');
  var empty = body.querySelector('.idp-empty');
  search.hidden = items.length <= SSO_SEARCH_MIN;
  input.value = '';
  empty.hidden = true;
  if (!items.length) {  /* lista vuota (config parziale): messaggio, mai pannello vuoto */
    empty.textContent = t('disco.spid.no_providers', 'Nessun provider disponibile al momento.');
    empty.hidden = false;
    return;
  }
  input.oninput = function() {
    var q = input.value.trim().toLowerCase(), n = 0;
    grid.querySelectorAll('.idp').forEach(function(x) {
      var ok = x.getAttribute('data-name').indexOf(q) >= 0;
      x.hidden = !ok; if (ok) n++;
    });
    empty.hidden = n > 0;
  };
  var ae = document.activeElement, pnl = ssoPanelEl();
  if (!search.hidden && SSO_DESKTOP.matches && SSO_PANEL.open
      && (ae === pnl || ae === document.body || ae === pnl.querySelector('.sso-panel-x'))) {
    input.focus({ preventScroll: true });
  }
}

function ssoOpenSpid(tile) {
  ssoPanelHead(t('disco.spid.idp_title', 'Scegli il tuo gestore di identità'),
               t('disco.spid.idp_subtitle', 'Accedi con le credenziali SPID che già possiedi.'),
               '/static/spid/spid-ico-circle-bb.svg', 'spid');
  ssoPanelOpen('spid', tile, function(body) {
    var search = document.createElement('label');
    search.className = 'idp-search'; search.hidden = true;
    search.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor"'
      + ' stroke-width="2.2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
    var input = document.createElement('input');
    input.type = 'search'; input.autocomplete = 'off'; input.setAttribute('data-autofocus', '');
    input.placeholder = t('disco.spid.search', 'Cerca il gestore');
    input.setAttribute('aria-label', input.placeholder);
    search.appendChild(input);
    var grid = document.createElement('div');
    grid.className = 'idps';
    grid.setAttribute('aria-label', t('disco.spid.idp_title', 'Scegli il tuo gestore di identità'));
    grid.setAttribute('role', 'group');
    var empty = document.createElement('p');
    empty.className = 'idp-empty'; empty.hidden = true; empty.setAttribute('role', 'status');
    empty.textContent = t('disco.spid.no_match', 'Nessun gestore con questo nome');
    var links = document.createElement('p');
    links.className = 'mdesc-links idp-links';
    [['https://www.spid.gov.it/richiedi-spid', 'disco.spid.get', 'Non hai SPID?'],
     ['https://www.spid.gov.it/serve-aiuto', 'disco.spid.help', 'Serve aiuto?']].forEach(function(l) {
      var a = document.createElement('a');
      a.href = l[0]; a.target = '_blank'; a.rel = 'noopener'; a.textContent = t(l[1], l[2]);
      links.appendChild(a);
    });
    body.append(search, grid, empty, links);
    grid.addEventListener('click', function(e) {
      var a = e.target.closest('a.idp');
      if (!a) return;
      if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;  /* nuova scheda: libera */
      e.preventDefault();
      if (grid.classList.contains('is-lock')) return;
      ssoGo(a, a.href, a.getAttribute('aria-label'), SSO_IDP_HOLD);
    });
    ssoGetIdps().then(function(list) {
      if (SSO_PANEL.kind === 'spid' && body.contains(grid)) ssoFillIdps(body, list);
    }).catch(function() {
      var p = document.createElement('p');
      p.className = 'idp-empty';
      p.textContent = t('disco.spid.no_providers', 'Nessun provider disponibile al momento.');
      grid.replaceWith(p);
    });
  });
}

/* Scelta fatta: il tasto toccato conferma (pulsa, ✓, barra), gli altri si spengono,
   annuncio per i lettori di schermo, poi si parte. Una sola volta per pagina. */
function ssoGo(el, href, name, hold) {
  if (SSO_GOING || !href || href === '#') return;
  SSO_GOING = true;
  el.classList.add('is-chosen');
  var box = el.closest('.idps, .mtiles');
  if (box) box.classList.add('is-busy');
  var live = document.getElementById('sso-live');
  if (live) live.textContent = t('disco.go.redirect', 'Ti stiamo portando al sito di {name}').replace('{name}', name);
  /* SSO_REDUCED: con movimento ridotto non c'è nulla da vedere, si parte subito */
  /* solo setTimeout: i frame di animazione si fermano se la finestra non è disegnata */
  SSO_GO_TIMER = setTimeout(function() {
    if (SSO_GOING) location.assign(href);
  }, SSO_REDUCED.matches ? 0 : (hold || 0));
}

/* Partenza annullata (pannello chiuso con Indietro/Esc/sfondo durante l'attesa,
   o ritorno dall'IdP): niente navigazione, pagina di nuovo utilizzabile. */
function ssoResetGo() {
  clearTimeout(SSO_GO_TIMER);
  SSO_GO_TIMER = null;
  SSO_GOING = false;
  document.querySelectorAll('.is-chosen, .is-busy').forEach(function(el) {
    el.classList.remove('is-chosen', 'is-busy');
  });
  var live = document.getElementById('sso-live');
  if (live) live.textContent = '';
}

/* Ritorno dall'IdP con il tasto indietro (bfcache): pagina di nuovo utilizzabile */
window.addEventListener('pageshow', function(e) {
  if (!e.persisted) return;
  ssoResetGo();
  document.querySelectorAll('.is-ghost').forEach(function(el) { el.classList.remove('is-ghost'); });
  ssoPanelClose({ instant: true, fromHistory: true });
  ssoDropPanelEntry(true);
});

/* La voce di cronologia del pannello è rimasta (ricarica, ritorno dall'IdP) ma il
   pannello è chiuso: si torna a quella precedente, che è la stessa pagina. */
function ssoDropPanelEntry(persisted) {
  if (!(history.state && history.state.ssoPanel)) return;
  try {
    /* ritorno dalla bfcache: la voce precedente è di questo stesso documento,
       back() è un passo silenzioso. Caricamento nuovo (ricarica, niente bfcache):
       la voce precedente è di un documento scartato e back() ricaricherebbe la
       pagina, quindi si toglie solo il marcatore. */
    if (persisted) history.back();
    else history.replaceState(null, '', location.href);
  } catch (e) { /* sandbox */ }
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
var SSO_PANEL = { open: false, kind: null, from: null, seq: 0, at: 0 };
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
  ico.textContent = '';
  ico.className = 'sso-panel-ico';
  if (icoSrc) {
    ico.className = 'sso-panel-ico mtile-ico mtile-ico--' + (icoMethod || 'spid');
    var img = document.createElement('img');
    img.src = icoSrc; img.alt = '';
    ico.appendChild(img);
  }
}

/* Focus nel pannello: campo di ricerca (desktop) solo se visibile, altrimenti ✕,
   altrimenti il pannello stesso (pannello "Apertura in corso…" senza ✕) */
function ssoPanelFocus(panel) {
  var f = SSO_DESKTOP.matches ? panel.querySelector('[data-autofocus]') : null;
  if (!f || f.offsetParent === null) f = panel.querySelector('.sso-panel-x');
  if (!f || f.offsetParent === null) { panel.setAttribute('tabindex', '-1'); f = panel; }
  f.focus({ preventScroll: true });
}

function ssoPanelOpen(kind, fromEl, fill) {
  var panel = ssoPanelEl(), scrim = document.getElementById('sso-scrim');
  var page = document.querySelector('.sso'), body = document.getElementById('sso-panel-body');
  if (!panel || !fromEl) return;
  /* cambio di pannello: la voce di cronologia resta quella già aggiunta */
  if (SSO_PANEL.open) ssoPanelClose({ instant: true, fromHistory: true });
  SSO_PANEL.seq++;
  SSO_PANEL.open = true; SSO_PANEL.kind = kind; SSO_PANEL.from = fromEl;
  SSO_PANEL.at = Date.now();
  panel.setAttribute('data-kind', kind);
  body.textContent = '';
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
    ssoPanelFocus(panel);
  }, 60);
}

/* opts.instant: senza animazione; opts.fromHistory: chiamata da popstate */
function ssoPanelClose(opts) {
  opts = opts || {};
  if (!SSO_PANEL.open) return;
  ssoResetGo();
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
  }, SSO_REDUCED.matches ? 0 : 480);
}

/* Elastico oltre il bordo per gli scroll interni (il bounce della pagina resta nativo).
   Usa la proprietà translate: le animazioni d'ingresso tengono transform. */
function ssoElastic(sc) {
  if (!sc || sc._ssoElastic) return;
  sc._ssoElastic = true;
  var off = 0, acc = 0, timer = null, ty = null, edge = null;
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
    if (SSO_REDUCED.matches) return;
    if ((e.deltaY < 0 && atTop()) || (e.deltaY > 0 && atBot())) {
      e.preventDefault();
      acc = Math.max(-220, Math.min(220, acc - e.deltaY * 0.5));
      off = rub(acc); apply(off);
      clearTimeout(timer); timer = setTimeout(release, 110);
    }
  }, { passive: false });
  sc.addEventListener('touchstart', function(e) { ty = e.touches[0].clientY; edge = null; }, { passive: true });
  sc.addEventListener('touchmove', function(e) {
    if (ty === null || SSO_REDUCED.matches) return;
    var y = e.touches[0].clientY, dir = y - ty;
    ty = y;
    if ((dir > 0 && atTop()) || (dir < 0 && atBot()) || edge !== null) {
      /* distanza misurata dal punto in cui si è arrivati al bordo, non dall'inizio del gesto */
      if (edge === null) edge = y - dir;
      var d = y - edge;
      if ((d > 0 && atTop()) || (d < 0 && atBot())) {
        if (e.cancelable) e.preventDefault();
        off = rub(d); apply(off);
      } else { edge = null; if (off) { off = 0; apply(0); } }
    }
  }, { passive: false });
  sc.addEventListener('touchend', function() { ty = null; edge = null; if (off) release(); });
}

/* Rimbalzo della pagina con rotella/trackpad oltre il bordo (anche se la pagina
   non scorre). Sul tocco resta quello nativo del telefono (iOS bounce, Android stretch). */
function ssoElasticPage() {
  var page = document.querySelector('.sso');
  if (!page) return;
  var acc = 0, timer = null;
  function rub(d) { return (d < 0 ? -1 : 1) * Math.pow(Math.abs(d), 0.7) * 1.6; }
  function apply(v, anim) {
    Array.prototype.forEach.call(page.children, function(k) {
      k.style.transition = anim ? 'translate .6s cubic-bezier(.34,1.45,.64,1)' : 'none';
      k.style.translate = v ? '0 ' + v + 'px' : '';
    });
  }
  window.addEventListener('wheel', function(e) {
    if (SSO_PANEL.open || e.ctrlKey || SSO_REDUCED.matches) return;  /* ctrl+rotella = zoom */
    if (e.target.closest && e.target.closest('.sso-lang-menu')) return;
    var el = document.scrollingElement || document.documentElement;
    var atTop = el.scrollTop <= 0, atBot = el.scrollTop + window.innerHeight >= el.scrollHeight - 1;
    /* al bordo la pagina non può scorrere in quella direzione: niente da bloccare,
       listener passivo (lo scroll resta sul thread del compositor) */
    if ((e.deltaY < 0 && atTop) || (e.deltaY > 0 && atBot)) {
      acc = Math.max(-220, Math.min(220, acc - e.deltaY * 0.5));
      apply(rub(acc));
      clearTimeout(timer);
      timer = setTimeout(function() { acc = 0; apply(0, true); }, 110);
    }
  }, { passive: true });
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
  ssoDropPanelEntry();  /* ricarica con la voce del pannello ancora in cronologia */
  var panel = ssoPanelEl();
  if (!panel) return;
  panel.querySelector('.sso-panel-x').addEventListener('click', function() { ssoPanelClose(); });
  /* il secondo click di un doppio click cade sulla scrim (il pannello sta ancora
     crescendo dalla tessera): nei primi SSO_TAP_GUARD ms non chiude */
  document.getElementById('sso-scrim').addEventListener('click', function() {
    if (Date.now() - SSO_PANEL.at < SSO_TAP_GUARD) return;
    ssoPanelClose();
  });
  ssoPanelDrag(panel);
  ssoElasticPage();
  var help = document.getElementById('help-open');
  if (help) help.addEventListener('click', function() { ssoOpenHelp(help); });
  var spid = document.getElementById('tile-spid');
  if (spid) spid.addEventListener('click', function() { ssoOpenSpid(spid); });
});

/* ============================================================
   CIE / IT-Wallet / eIDAS: la tessera si allarga nel pannello
   "Apertura in corso…"; si parte quando il pannello ha finito di crescere.
   ============================================================ */
var SSO_ICONS = {
  cie: '/static/cie/cie_white.svg',
  itwallet: '/static/itwallet/it-wallet-mark-white.svg',
  eidas: '/static/eidas/ficep-it-eidas-ybw.svg'
};

function ssoOpenGo(tile) {
  var m = tile.getAttribute('data-method');
  var href = tile.getAttribute('href');
  if (SSO_GOING || !href || href === '#') return;
  var name = (tile.querySelector('.mtile-name') || tile).textContent.trim();
  var title = tile.getAttribute('aria-label') || name;
  ssoPanelHead(title, '');
  ssoPanelOpen('go', tile, function(body) {
    var box = document.createElement('div');
    box.className = 'go-box';
    var ico = document.createElement('span');
    ico.className = 'mtile-ico mtile-ico--' + m + ' go-ico';
    var img = document.createElement('img');
    img.src = SSO_ICONS[m] || ''; img.alt = '';
    ico.appendChild(img);
    ssoFeedbackBits(ico);
    var b = document.createElement('p');
    b.className = 'go-title'; b.textContent = title;
    var s2 = document.createElement('p');
    s2.className = 'go-loading'; s2.textContent = t('disco.go.loading', 'Apertura in corso…');
    var s3 = document.createElement('p');
    s3.className = 'go-redirect';
    s3.textContent = t('disco.go.redirect', 'Ti stiamo portando al sito di {name}').replace('{name}', name);
    var bar = document.createElement('div');
    bar.className = 'go-bar';
    box.append(ico, b, s2, s3, bar);
    body.appendChild(box);
  });
  ssoGo(tile, href, name, SSO_GO_HOLD);
}

document.addEventListener('DOMContentLoaded', function() {
  document.querySelectorAll('a.mtile[data-method]').forEach(function(tile) {
    tile.addEventListener('click', function(e) {
      if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;  /* nuova scheda: libera */
      e.preventDefault();
      ssoOpenGo(tile);
    });
  });
});
