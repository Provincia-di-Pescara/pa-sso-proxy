# Discovery animata — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Riscrivere la discovery (`disco.html`) con tessere di metodo, pannello/finestra che nasce dalla tessera, feedback sul tasto cliccato, selettore lingua animato, elastico negli scroll interni e loghi IdP serviti in locale, senza cambiare la logica di abilitazione dei metodi.

**Architecture:** La logica JS esce dallo `<script>` inline e va in `sso/disco.js`, divisa in sezioni: i18n, metodi, pannello, gestori, feedback, lingua, elastico. La mappa dei loghi sta in `sso/idp-logos.js`; gli stili della sola disco in `sso/disco.css`, con `sso.css` che resta il CSS condiviso con le pagine errore/QR. Un solo elemento `#sso-panel` fa sia da pannello dal basso (< 768 px) sia da finestra centrata (≥ 768 px). Il contenuto cambia in base al tipo (`spid` / `help` / `go`) e il morph parte sempre dalla tessera che l'ha aperto.

**Tech Stack:** HTML statico, CSS, JS vanilla in ES5 come il file di oggi (`var`, `function`, niente moduli né build), pytest per i controlli statici, stack locale (`docker compose`) e Playwright (MCP) per le verifiche nel browser.

**Spec:** `docs/superpowers/specs/2026-12-18-disco-motion-redesign-design.md` (mock di riferimento: `.superpowers/brainstorm/1598-1797613990/content/all-morph-v3.html`, solo locale; se mock e spec divergono, vale lo spec).

## Global Constraints

- Nessuna risorsa caricata da altri domini (il browser contatta solo il proxy): niente `https://` in `src`/`href`/`url()` di disco.html, disco.js, disco.css, idp-logos.js, tranne i link di navigazione `<a target="_blank">` già esistenti verso siti istituzionali.
- Niente librerie: solo CSS e JS vanilla.
- Contratto invariato:
  - `ssoEnable` solo con `login_url`;
  - `legal_entity=1` → solo SPID;
  - IT-Wallet `test_only` → solo con `verifica=1`;
  - IdP `"test": true` → solo con `verifica=1`;
  - URL di login `DISCO_EP + '?entityID=' + encodeURIComponent(id) + '&return=' + encodeURIComponent(DISCO_EP)`.
- Breakpoint unico `@media (min-width: 768px)`.
- Ordine dei gestori casuale, con un nuovo rimescolamento a ogni apertura del pannello; mai un gestore in evidenza.
- `prefers-reduced-motion: reduce` porta a ~0 tutte le durate.
- Durate (spec): ingresso 600–700 ms con 70 ms di cascata; pressione 120 ms; pannello 500 ms; finestra 450 ms; gestori in sola dissolvenza 450 ms con 28 ms di cascata; molla 550–600 ms; blocco click 400 ms; timeout `eid-<lang>.json` 1500 ms.
- Elastico: `sign(d)·|d|^0.7·1.6`, spinta massima 220 px, rilascio 110 ms dopo l'ultimo evento rotella, applicato con la proprietà CSS `translate`, non `transform`.
- Chiudere il pannello trascinandolo: soglia 110 px.
- Ogni testo nuovo è una chiave i18n presente in tutti e 5 i cataloghi (`it en fr de es`). I placeholder usano la sintassi `{name}`.
- Focus visibile: `3px solid #ffb400`.
- Le pagine errore/QR (`satosa/public/templates/*.html`) non cambiano aspetto. `sso.css` conserva le classi che usano: `sso*`, `gov*`, `btn-*`, `itw-*`, `sr-only`, `version`, `agid`, `links-placeholder`, `neutral`, `warn`, `err`.

## Review Focus

1. **`eid-<lang>.json` lento o in errore.** Il cittadino deve vedere solo SPID, mai tessere che compaiono e spostano la griglia dopo il timeout. Test nel Task 3.
2. **Indietro dal sito dell'IdP** (bfcache). La pagina torna usabile: nessuna tessera fantasma, nessun `busy`, nessun pannello "Apertura in corso…" aperto. Test nel Task 5.
3. **Tasto indietro con il pannello aperto.** Chiude il pannello e la pagina resta; un secondo indietro esce dalla pagina. Test nel Task 4.
4. **Solo tastiera.** Tab sulle tessere, Invio apre, il focus resta nel pannello, Esc chiude e il focus torna sulla tessera. Test nel Task 4.
5. **Lista gestori assente o vuota** (fetch di `spid-idps-default.json` fallito, ricerca senza risultati). Messaggio nel pannello, mai pannello vuoto. Test nel Task 5.

---

### Task 1: Loghi IdP locali e risolutore

**Files:**
- Create: `satosa/public/static/spid/idp/` con i 12 file della tabella dello spec e `LICENSE-spid-sp-access-button.md`
- Create: `satosa/public/static/sso/idp-logos.js`
- Create: `satosa/tests/test_disco_logos.py`
- Delete: `.claude/design/assets/idp/` (SVG senza stili, non usati)

**Interfaces:**
- Produces: la funzione globale `ssoIdpLogo(idp)`.
  - Input: `idp` = `{entity_id: string, logo_uri: string}`.
  - Output: `string | null`.
  - Ordine di ricerca:
    1. `SSO_IDP_LOGO_BY_ENTITY[idp.entity_id]`;
    2. basename di `logo_uri`, se presente in `SSO_IDP_LOGO_FILES`;
    3. `logo_uri` restituito così com'è, se comincia con `/static/`;
    4. altrimenti `null`.

  Restituisce `'/static/spid/idp/<file>'` oppure il `logo_uri` locale. Globali: `var SSO_IDP_LOGO_FILES` (array dei 12 nomi di file) e `var SSO_IDP_LOGO_BY_ENTITY` (oggetto `entity_id` → nome file).

- [ ] **Step 1: Write the failing test** `satosa/tests/test_disco_logos.py`. Stesso schema di skip dei test disco: radice `_STATIC` host o `/satosa_proxy/static`.
  - `test_logo_files_exist`: per ogni nome in `SSO_IDP_LOGO_FILES` (letto con la regex `SSO_IDP_LOGO_FILES\s*=\s*\[(.*?)\]` da `sso/idp-logos.js`), `spid/idp/<nome>` esiste ed è > 0 byte; i nomi sono esattamente 12.
  - `test_entity_map_points_to_known_files`: ogni valore di `SSO_IDP_LOGO_BY_ENTITY` è in `SSO_IDP_LOGO_FILES`. La mappa contiene `https://posteid.poste.it` → `spid-idp-posteid.svg` e `https://identity.sieltecloud.it` → `spid-idp-sielteid.svg`.
  - `test_logos_have_no_script`: nessun file `spid/idp/*.svg` contiene `<script`, `javascript:` o attributi `on\w+=` (regex con `re.IGNORECASE`, per CodeQL `py/bad-tag-filter`).
  - `test_license_present`: `spid/idp/LICENSE-spid-sp-access-button.md` contiene `EUPL` e `marchi registrati`.
- [ ] **Step 2: Run** `cd satosa && python -m pytest tests/test_disco_logos.py -v`. Expected: FAIL (file assenti).
- [ ] **Step 3: Download the logos** from `https://raw.githubusercontent.com/italia/spid-sp-access-button/66b165b8b8390209cef767f9475391d3e5f3b15e/src/production/img/<file>` and the repository's `LICENSE` from the same commit. Open each file before committing (`<script`, external `href`: none expected). Write `idp-logos.js` (header comment: source and commit, "used as they are").
- [ ] **Step 4: Run** the same test. Expected: PASS.
- [ ] **Step 5: Commit** `feat(disco): serve SPID IdP logos locally (no jsDelivr)`.

### Task 2: Logica JS spostata in `sso/disco.js` (rifattorizzazione, nessun cambio di comportamento)

**Files:**
- Create: `satosa/public/static/sso/disco.js` (contenuto dello `<script>` inline di oggi, invariato)
- Modify: `satosa/public/static/disco.html` (lo `<script>` inline diventa `<script src="/static/sso/idp-logos.js"></script><script src="/static/sso/disco.js"></script>` prima di `</body>`)
- Modify: `satosa/tests/test_disco_itwallet.py`, `satosa/tests/test_i18n_catalog.py::test_disco_keys_exist` (leggono `disco.html` + `sso/disco.js` concatenati)

**Interfaces:**
- Produces: `sso/disco.js` come unico file della logica della disco; i Task 3–7 lo modificano. Funzioni esistenti mantenute con lo stesso nome: `ssoNormLang`, `ssoResolveLang`, `t`, `ssoApplyI18n`, `ssoLoadLang`, `ssoSetLang`, `ssoEnable`, `ssoShuffle`, `ssoLoadIdps`. Variabili: `DISCO_EP`, `LEGAL_ENTITY`, `VERIFICA`, `SSO_LANG`, `SSO_DICT`.

- [ ] **Step 1:** Change the two tests to read `html + js` (helper `_disco_source()` that concatenates `disco.html` and `sso/disco.js` when present). Run `cd satosa && python -m pytest tests/test_disco_itwallet.py tests/test_i18n_catalog.py -v`. Expected: PASS (nothing moved yet).
- [ ] **Step 2:** Move the script verbatim. Run the same command plus `tests/test_disco_layout.py`. Expected: PASS.
- [ ] **Step 3: Verify in the browser.** `docker compose up -d --build`, open `/static/disco.html` at 375×812 and 1280×800. Expected:
  - same look as before;
  - CIE/eIDAS/IT-Wallet visible as configured;
  - the SPID list opens;
  - console without errors.
- [ ] **Step 4: Commit** `refactor(disco): move page logic to sso/disco.js`.

### Task 3: Tessere di metodo, layout, avvio e chiavi i18n

**Files:**
- Modify: `satosa/public/static/disco.html`. Al posto di `.sso-tabs`, `.mth-list` e `.trust` per metodo:
  - `<div class="mtiles" id="mtiles" data-count="1">` con 4 tessere:
    - `<button class="mtile" id="tile-spid" data-method="spid">`;
    - `<a class="mtile" id="tile-cie|tile-itwallet|tile-eidas" data-method="…" href="#" hidden>`;
  - ogni tessera contiene `.mtile-ico` (icona ufficiale di oggi), `.mtile-name`, `.mtile-sub` (`data-i18n="disco.tile.<metodo>"`);
  - sotto: `<p class="mhelp"><span data-i18n="disco.help.prompt"></span> <button type="button" id="help-open" data-i18n="disco.help.action"></button></p>`.
- Create: `satosa/public/static/sso/disco.css`, collegato dopo `sso.css`.
- Modify: `satosa/public/static/sso/sso.css`. Togliere le regole che usa solo la disco: `.mth*`, `.idp-*`, `.sso-tab*`, `.trust*`, `.sso-appctx*`, `.sso-kicker`, `.sso-legal-entity-note`. Spostarle in `disco.css` dove servono ancora.
- Modify: `satosa/public/static/sso/disco.js`. `ssoEnable(name, url)` mostra `#tile-<name>`, imposta `href` e aggiorna `data-count`.
- Modify: `satosa/public/static/i18n/{it,en,fr,de,es}.json`.
- Rewrite: `satosa/tests/test_disco_layout.py`

**Interfaces:**
- Produces:
  - `ssoComposeMethods(data|null)`: abilita i metodi da `eid-<lang>.json`, poi imposta `#mtiles[data-count]` e aggiunge `.is-ready`, che avvia la rivelazione. Si chiama **una sola volta**: alla risposta, oppure con `null` dopo 1500 ms (un JSON in ritardo viene ignorato).
  - Classe `.mtile` (usata dai Task 4–6) e attributo `data-method`.
  - Chiavi i18n (Task 4–7 le usano):
    - `disco.tile.spid|cie|itwallet|eidas`;
    - `disco.help.prompt|action|title|subtitle`;
    - `disco.spid.search`, `disco.spid.no_match`;
    - `disco.go.loading` ("Apertura in corso…");
    - `disco.go.redirect` ("Ti stiamo portando al sito di {name}");
    - `common.close`.
  - Testi italiani dal mock: sottotitoli "Con il tuo gestore", "Carta d'Identità", "App IO", "Cittadini UE"; "Non sai quale scegliere?" / "Ti aiutiamo"; "Quale identità digitale?" / "Tutte valgono allo stesso modo"; "Cerca il gestore"; "Nessun gestore con questo nome"; "Chiudi".
  - Chiavi tolte: `disco.*.what_is`, `disco.tabs_label`; ricontrollare che nessun template le usi.

- [ ] **Step 1: Write the failing tests** in `test_disco_layout.py`:
  - `test_tiles_for_all_methods`: `id="tile-spid|cie|itwallet|eidas"` presenti; quelle opzionali hanno `hidden`; `tile-spid` è un `<button`.
  - `test_no_old_markup`: nessuna occorrenza di `sso-tabs`, `role="tab"`, `mth-more`, `cdn.jsdelivr.net`.
  - `test_compose_once_with_timeout`: `disco.js` contiene `function ssoComposeMethods(` e `1500`.
  - `test_css_breakpoint_and_reduced_motion`: `disco.css` contiene `@media (min-width: 768px)` e `prefers-reduced-motion: reduce`.
  - `test_tiles_do_not_move_on_entry`: nella regola `.is-ready .mtile` di `disco.css` c'è `clip-path` e non c'è `translate`.

  Run `cd satosa && python -m pytest tests/test_disco_layout.py tests/test_i18n_catalog.py -v`. Expected: FAIL.
- [ ] **Step 2: Implement** markup, `disco.css` (griglia: `data-count` 4 → 2×2 mobile / 1×4 desktop; 3 → terza larga su mobile / 1×3; 1 → tessera SPID larga, testo "Entra con SPID") and `ssoComposeMethods`, with the keys in all 5 catalogues (translations written by the implementer, same placeholders). Page entry: `clip-path` cascade + 10 px on header/texts.
- [ ] **Step 3: Run** the tests of step 1. Expected: PASS.
- [ ] **Step 4: Verify in the browser** (Review Focus 1). In DevTools/Playwright block `**/locales/eid-*.json` with a 3 s delay. Expected:
  - for 1.5 s the tile area stays empty;
  - then only SPID appears, wide;
  - after 3 s nothing changes.

  Without the block: 4 tiles with `data-count="4"`. Check also `?legal_entity=1` (only SPID plus the yellow notice) and 375 px with everything above the fold.
- [ ] **Step 5: Commit** `feat(disco): method tiles, single composition after eid config`.

### Task 4: Pannello unico con morph dalla tessera (pannello dal basso / finestra)

**Files:**
- Modify: `disco.html`. Aggiungere prima del footer:
  - `<div class="sso-scrim" id="sso-scrim" hidden></div>`;
  - `<div class="sso-panel" id="sso-panel" role="dialog" aria-modal="true" aria-labelledby="sso-panel-title" hidden>` con `.sso-panel-grab` (solo mobile), `.sso-panel-head` (`#sso-panel-title`, sottotitolo, `button.sso-panel-x` con `aria-label` = `common.close`) e `.sso-panel-body`;
  - `<div class="sr-only" id="sso-live" aria-live="polite"></div>`.
- Modify: `disco.css`, `disco.js`

**Interfaces:**
- Consumes: `.mtile`, `#help-open` (Task 3).
- Produces:
  - `ssoPanelOpen(kind, fromEl, fill)`:
    - `kind` è `'spid' | 'help' | 'go'`;
    - `fill(bodyEl)` riempie il contenuto;
    - imposta il titolo con `fill` o prima della chiamata;
    - salva `fromEl` come origine.
  - `ssoPanelClose(opts)`: `opts = {instant?: boolean, fromHistory?: boolean}`.
  - `ssoElastic(scrollEl)`.
  - Classi: `.sso-panel.is-open`, `.is-ghost` (sulla tessera d'origine), `body.is-staged` (pagina arretrata).

  Algoritmo del morph, da spec e mock `all-morph-v3.html`:
  1. il pannello sta già nella posizione finale; si misurano il suo rettangolo e quello della tessera **a pagina non arretrata**;
  2. se la tessera è fuori dal rettangolo in verticale, spostamento iniziale = distanza (`--sy`);
  3. `clip-path: inset(t r b l round 20px)` sul rettangolo della tessera;
  4. si toglie la transizione per un frame, poi si aggiunge `.is-open`: inset 0, `--sy:0`.

  La chiusura fa lo stesso al contrario, misurando con `body.is-staged` tolta.

  Storia: all'apertura `history.pushState({ssoPanel: 1}, '')`; `popstate` → `ssoPanelClose({fromHistory: true})`. Una chiusura non da `popstate` chiama `history.back()`, se lo stato corrente è il nostro.

- [ ] **Step 1: Write the failing static test** `test_panel_dialog` in `test_disco_layout.py`:
  - `id="sso-panel"` con `role="dialog"` e `aria-modal="true"`;
  - `disco.js` contiene `function ssoPanelOpen(`, `function ssoPanelClose(`, `history.pushState`, `popstate`, `function ssoElastic(`;
  - `disco.css` usa `translate:` per l'elastico e `clip-path` per `.sso-panel`.

  Run. Expected: FAIL.
- [ ] **Step 2: Implement.**
  - Panel: mobile bottom sheet (max-height 84%, radius 26/26/0/0, grab only from the handle with `touch-action: none`, rubber band upwards, threshold 110 px). Desktop dialog (460 px, centred, radius 22, scrim with `blur(2px)`).
  - Staging: `body.is-staged` with `.sso` at `scale(.93)` mobile / `.97` desktop.
  - Focus: on open, to the search field (desktop) or `.sso-panel-x` (mobile); Tab cycles inside; Esc closes; focus back to `fromEl`.
  - `ssoElastic` on `.sso-panel-body`, with `overscroll-behavior: contain`.
  - `#help-open` → `ssoPanelOpen('help', …)` with one block per **visible** method (existing description and links keys).
- [ ] **Step 3: Run** the static test. Expected: PASS.
- [ ] **Step 4: Verify in the browser at 375×812 and 1280×800** (Review Focus 3, 4):
  - **Morph:** clicking "Ti aiutiamo", the panel's `clip-path` at 0 ms equals the button's rectangle; at 600 ms it is `inset(0px …)`.
  - **Tasto indietro:** `history.back()` with the panel open closes it and the URL stays the same; a second `back()` leaves the page.
  - **Tastiera:** Tab ×N stays inside; Esc closes and `document.activeElement` is the button.
  - **Riduci movimento:** with `prefers-reduced-motion: reduce` emulated, it opens instantly.
- [ ] **Step 5: Commit** `feat(disco): shared panel that grows from its tile`.

### Task 5: Pannello SPID e feedback sul gestore

**Files:**
- Modify: `disco.js` (`ssoLoadIdps` riscritta), `disco.css`
- Modify: `test_disco_layout.py`

**Interfaces:**
- Consumes: `ssoPanelOpen`, `ssoPanelClose`, `ssoElastic` (Task 4); `ssoIdpLogo` (Task 1); `disco.spid.search|no_match` (Task 3).
- Produces:
  - `ssoGo(el, href, name)`:
    - una sola volta per pagina (flag `SSO_GOING`);
    - aggiunge `.is-chosen` a `el` e `.is-busy` al contenitore;
    - scrive `t('disco.go.redirect')` con `{name}` in `#sso-live`;
    - poi, dopo due `requestAnimationFrame`, chiama `location.assign(href)`.
  - Listener `pageshow` (`e.persisted`): azzera `SSO_GOING`, toglie `.is-chosen`/`.is-busy`/`.is-ghost` e chiama `ssoPanelClose({instant: true})`.

- [ ] **Step 1: Write the failing static test** `test_spid_panel_rules`:
  - `disco.js` contiene `function ssoGo(`, `pageshow`, `400` (blocco click) e `ssoShuffle(` dentro la funzione chiamata a ogni apertura;
  - il `fetch('/static/js/spid-idps-default.json'` compare una sola volta;
  - nessun `logo_uri` usato in `img.src` senza `ssoIdpLogo(`.

  Run. Expected: FAIL.
- [ ] **Step 2: Implement.**
  - `#tile-spid` → `ssoPanelOpen('spid', tile, fill)`.
  - IdP list cached after the first fetch, shuffled at every open, filtered `VERIFICA || !idp.test`.
  - IdP tile `<a class="idp" href=… aria-label=name>`: logo from `ssoIdpLogo`, otherwise the name as text; 3 columns, 72 px, gap 10.
  - Grid with `pointer-events: none` for 400 ms after opening.
  - Entry by opacity only (28 ms cascade).
  - Search visible only with more than 8 IdPs: filter on `organization_name` (case-insensitive, contains), message `disco.spid.no_match`.
  - Fetch failure: existing `disco.spid.no_providers` message inside the panel.
  - Click → `ssoGo` with pulse 1→1.06→1, green border, ✓ drawn by `stroke-dashoffset`, indeterminate bar on the bottom edge, other tiles at .35. Middle click and Ctrl+click are not intercepted.
- [ ] **Step 3: Run** the static test. Expected: PASS.
- [ ] **Step 4: Verify in the browser** (Review Focus 2, 5):
  - **Doppio click:** double click on SPID → no navigation.
  - **Ordine casuale:** open, close and reopen → order changes; no request to `cdn.jsdelivr.net` (network panel).
  - **Ricerca:** "zzz" → `disco.spid.no_match`.
  - **Lista assente:** with `**/spid-idps-default.json` blocked → `no_providers`.
  - **Ritorno dall'IdP:** click an IdP, then `history.back()` → page usable (bfcache: in Chrome check `pageshow.persisted`; with no bfcache, a normal reload is fine as well).
- [ ] **Step 5: Commit** `feat(disco): SPID provider panel with in-tile feedback`.

### Task 6: CIE / IT-Wallet / eIDAS si allargano con "Apertura in corso…"

**Files:** Modify `disco.js`, `disco.css`, `test_disco_layout.py`

**Interfaces:**
- Consumes: `ssoPanelOpen('go', tile, fill)`, `ssoGo`.
- Produces: nessuna interfaccia nuova.

- [ ] **Step 1: Write the failing static test** `test_direct_methods_go_panel`: `disco.js` contiene `ssoPanelOpen('go'` e `disco.go.loading`. Run. Expected: FAIL.
- [ ] **Step 2: Implement.**
  - Click (plain left click, no modifier keys) on `a.mtile[data-method!=spid]` → `preventDefault`, `ssoPanelOpen('go', tile, …)`.
  - Panel content: large logo (76 px) with ✓ drawn after 350 ms, "Entra con …" (existing `disco.<m>.button` keys), `disco.go.loading`, `disco.go.redirect`, indeterminate bar. No ✕, no handle.
  - Then `ssoGo(tile, tile.href, name)` **in the same click**: navigation does not wait for the animation.
- [ ] **Step 3: Run** the test. Expected: PASS.
- [ ] **Step 4: Verify in the browser.**
  - On CIE at 375 px, intercepting navigation with `page.route` (abort) to look at the state: the panel starts at the tile's `top` and ends in its final position.
  - The navigation request starts within 50 ms of the click.
  - On desktop the same in the dialog.
- [ ] **Step 5: Commit** `feat(disco): direct methods grow into a loading panel`.

### Task 7: Selettore lingua animato

**Files:** Modify `disco.html` (`<label class="sso-lang">…<select>` → `<div class="sso-lang">` con `button#sso-lang-btn[aria-haspopup=listbox][aria-expanded=false]` e `ul#sso-lang-menu[role=listbox][hidden]` con 5 `li[role=option][data-lang]`, nomi delle lingue nella loro lingua come oggi), `disco.css`, `disco.js`, `test_disco_layout.py`

**Interfaces:**
- Consumes: `ssoSetLang`, `ssoApplyI18n`.
- Produces: `ssoSwapText(apply)`:
  1. aggiunge `.is-swapping` a `.sso` (testi `[data-i18n]` a opacità 0, `blur(4px)`, 3 px, 160 ms);
  2. chiama `apply()`;
  3. toglie la classe al frame successivo.

  `ssoSetLang` la usa per i cambi successivi al primo caricamento.

- [ ] **Step 1: Write the failing static test** `test_lang_listbox`:
  - `aria-haspopup="listbox"`, `role="listbox"` e 5 `role="option"` in disco.html;
  - `sso-lang-select` assente;
  - `function ssoSwapText(` in disco.js.

  Run. Expected: FAIL.
- [ ] **Step 2: Implement.**
  - Menu: `scale(.85→1)` + fade + blur from the top-right corner, 35 ms cascade, ✓ on the active language.
  - Keyboard: ↑/↓ (instant movement, rule #7), Enter, Esc; outside click closes; focus back to the button.
  - On selection: same cookie as today; text replaced through `ssoSwapText`; the button label is `SSO_LANG.toUpperCase()`.
- [ ] **Step 3: Run** the static test. Expected: PASS.
- [ ] **Step 4: Verify in the browser.**
  - With the keyboard only: open, choose EN → texts in English, `sso_lang=en` cookie, focus on the button.
  - Reload → EN kept.
  - `qr_code.html`/error pages: unchanged screenshot (they keep the native select).
- [ ] **Step 5: Commit** `feat(disco): animated language menu with text crossfade`.

### Task 8: Rifinitura, documentazione e versione

**Files:**
- Modify: `CLAUDE.md`. Sezioni "i18n pagine utente" e "IT-Wallet": tab → tessere, ordine SPID, CIE, IT-Wallet, eIDAS. Nuova riga: loghi IdP in `static/spid/idp/` con mappa in `sso/idp-logos.js`; un gestore nuovo nel registro compare come nome in testo finché il suo logo non viene aggiunto.
- Modify: `publiccode.yml` (`softwareVersion: "1.2.0"`, `releaseDate` = data del merge)
- Create: `docs/releases/v1.2.0.md` (modello `docs/releases/README.md`; `### Sicurezza`: loghi IdP non più caricati da jsDelivr, l'IP dei cittadini non arriva a terzi)

- [ ] **Step 1: Run** the full suite. Commands:
  - `cd satosa && python -m pytest tests/test_disco_layout.py tests/test_disco_logos.py tests/test_disco_itwallet.py tests/test_i18n_catalog.py -v`
  - `cd config-api && pytest`

  Expected: all PASS.
- [ ] **Step 2: Run** `scripts/smoke-stack.sh` (static assets: disco.js, disco.css and idp-logos.js are picked up by the `src`/`href` grep). Expected: OK.
- [ ] **Step 3: Take screenshots at 375×812 and 1280×800** of:
  - 4 / 3 / 1 methods;
  - `legal_entity=1`;
  - `/verifica` with test IdPs (`verifica=1`: Demo/Validator in the panel);
  - SPID panel open;
  - IdP tile loading;
  - CIE "Apertura in corso…";
  - language menu open;
  - `spid_login_error` and `qr_code` pages.

  Expected: no overlap, no image missing, error/QR pages identical to `main`.
- [ ] **Step 4: Commit** `docs: v1.2.0 notes, CLAUDE.md for the new discovery`. Then `git checkout -- config-api/.coverage` if the run changed it.
