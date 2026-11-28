# Discovery redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On mobile (<768 px) the discovery page shows a stack of equal login buttons. On desktop (≥768 px) it shows a segmented selector. The visibility logic does not change.

**Architecture:** A single DOM in `disco.html`, with one `panel-<name>` per method. `sso.css` changes the layout at the breakpoint. On mobile every enabled panel is visible and the segmented bar is hidden. On desktop only the selected panel is visible (class `is-unselected`). A panel starts with `hidden` and becomes visible only when its method is enabled (`login_url` configured). SPID is always enabled.

**Tech Stack:** Static HTML/CSS/vanilla JS served by SATOSA, i18n JSON catalog, and pytest with static parsing (`satosa/tests`).

**Spec:** `docs/superpowers/specs/2026-11-28-disco-redesign-design.md`

## Global Constraints

- Breakpoint at 768 px (`min-width: 768px` = desktop). The SPID IdP grid uses 2 columns below 480 px.
- Method buttons: height 52 px, 52 px logo block on the left, background `#06c`, hover `#004d99`. Same color for all 4.
- Segmented bar: background `--bg-2`, radius 10 px, padding 4 px, segments 48 px tall, active segment white with a shadow. Hidden when only one method is visible.
- Keep the ids `tab-<name>`, `panel-<name>`, `spid-toggle`, `spid-idp-panel`, `spid-idp-list`, `cie-login-btn`, `eidas-login-btn`, `itwallet-login-btn`, `legal-entity-note`. `tab-cie`/`tab-eidas`/`tab-itwallet` stay `style="display:none"` until enabled.
- No external resources. Every i18n key goes into all 5 JSON files (`it/en/fr/de/es`). Remove keys that end up unused.
- Visibility logic stays the same: `!LEGAL_ENTITY`, `(!itw.test_only || VERIFICA)`, `login_url` present.

## Review Focus

- Only one method visible (legal entity → SPID only): no segmented bar on desktop, and no empty gap or orphan "Cos'è" on mobile.
- Two or three methods: segments evenly spaced on desktop, and none of the disabled methods visible on mobile.
- Crossing the breakpoint (window resize or phone rotation): the desktop selection stays consistent, and on mobile no enabled panel stays hidden.
- Long translated names (de/fr) in the segments at 768 px: they must not overflow the card.
- Keyboard: arrows between segments on desktop, Tab reaches every button on mobile, and focus stays visible on a blue background.

---

### Task 1: Markup, CSS and JS of the new layout

**Files:**
- Modify: `satosa/public/static/disco.html`
- Modify: `satosa/public/static/sso/sso.css`
- Test: `satosa/tests/test_disco_layout.py` (new), `satosa/tests/test_disco_itwallet.py` (existing, must stay green)

**Interfaces:**
- Produces: in each panel the classes `mth-btn`, `mth-more` (button with `aria-expanded` and `aria-controls="info-<name>"`) and `mth-info` (`id="info-<name>"`, `hidden`). The tab bar is `.sso-tabs` with `role="tablist"`. JS: `ssoTab(name)`, `ssoEnable(name, url)` (shows the tab and the panel and sets the href), `ssoSyncTabs()` (hides the bar when fewer than 2 tabs are visible, and selects the first visible tab if the current one is disabled).
- Consumes: the i18n keys from Task 2 (`disco.<name>.what_is`, `common.gov_site_short`). Task 2 adds them to the catalog.

- [ ] **Step 1: Write `test_disco_layout.py`** (same `_CANDIDATES`/skip pattern as `test_disco_itwallet.py`):
  - `test_each_method_has_button_and_info`: for `spid, cie, itwallet, eidas` the block `id="panel-<n>"` contains `class="mth-btn`, `aria-controls="info-<n>"` and `id="info-<n>"`.
  - `test_optional_panels_hidden_until_enabled`: the opening tag of `panel-cie/eidas/itwallet` has `hidden`, and the one of `panel-spid` does not.
  - `test_no_old_tab_only_markup`: `onclick="ssoToggleSpidList()"` and `class="cie-panel"` are gone.
  - `test_sync_tabs_hides_bar_with_single_method`: the JS contains `function ssoSyncTabs` and the bar is hidden when there are fewer than 2 visible tabs (`< 2`).
  - `test_css_breakpoint`: `sso.css` contains `@media (min-width: 768px)` and `.mth-btn`.
- [ ] **Step 2:** `cd satosa && python -m pytest tests/test_disco_layout.py -q` → FAIL.
- [ ] **Step 3:** Rewrite the card in `disco.html` following the spec, starting from the approved mockup (`.playwright-mcp/disco-www/mockup3.html`, variant `v1`):
  - brand row on mobile;
  - short PA bar (`common.gov_site_short` shown below 480 px);
  - segments with an icon in a square;
  - panels with `mth-btn`, then the SPID IdP panel, then `mth-more` and `mth-info`;
  - one institutional logo row (`data-for`).

  JS:
  - `ssoTab` also updates `is-unselected`, the logo row, and `tabindex`/arrow keys on the segments;
  - the `eid-<lang>.json` blocks call `ssoEnable`, then `ssoSyncTabs()`;
  - the "Cos'è" buttons toggle `hidden` on `mth-info`.
- [ ] **Step 4:** `sso.css`:
  - drop the old tab/cie-panel/eidas-btn rules;
  - add the `mth-*` rules, the segment rules under `min-width: 768px`, and the mobile rules (brand row, IdP grid with 2 columns below 480 px);
  - on desktop `.mth-info` is always visible and comes before the button (`order`), and `.mth-more` is hidden.
- [ ] **Step 5:** `cd satosa && python -m pytest tests/test_disco_layout.py tests/test_disco_itwallet.py -q` → PASS.
- [ ] **Step 6:** Commit `feat(disco): stacked buttons on mobile, segmented selector on desktop`.

### Task 2: i18n catalog

**Files:**
- Modify: `satosa/public/static/i18n/{it,en,fr,de,es}.json`
- Test: `satosa/tests/test_i18n_catalog.py` (existing)

**Interfaces:**
- Produces:
  - `disco.lead` = "Scegli come vuoi accedere.";
  - `disco.spid.what_is` "Cos'è SPID?", `disco.cie.what_is` "Cos'è la CIE?", `disco.itwallet.what_is` "Cos'è IT-Wallet?", `disco.eidas.what_is` "Cos'è eIDAS?";
  - `common.gov_site_short` "Sito ufficiale";
  - short descriptions `disco.spid.description_html`, `disco.cie.description_html`, `disco.itwallet.description`, `disco.eidas.description` (mockup text);
  - `disco.more_info` "Maggiori informazioni" (shared link label).

- [ ] **Step 1:** `python -m pytest satosa/tests/test_i18n_catalog.py -q` → FAIL (keys used in Task 1 are missing).
- [ ] **Step 2:** Add and update the keys in all 5 files with real translations. Remove keys no longer used by `disco.html`, after checking with grep that the plugins/templates do not use them either.
- [ ] **Step 3:** `python -m pytest satosa/tests/test_i18n_catalog.py satosa/tests/test_disco_layout.py satosa/tests/test_disco_itwallet.py -q` → PASS.
- [ ] **Step 4:** Commit `feat(i18n): short discovery texts and "what is" labels`.

### Task 3: Visual check and PR

- [ ] **Step 1:** Serve `satosa/public/static` with a fake `locales/eid-it.json` (4 methods), then the variants with SPID only (`?legal_entity=1`) and with 2 methods (no eIDAS/IT-Wallet). Take screenshots at 1280, 768, 680 and 375 px, in Italian and German.
- [ ] **Step 2:** Check the Review Focus points: keyboard on the segments, resize across 768 px, no horizontal scroll at 375 px.
- [ ] **Step 3:** `cd config-api && python -m pytest tests/test_csp_templates.py -q` → PASS. `git checkout -- config-api/.coverage`.
- [ ] **Step 4:** Push the branch, open the PR (body ending with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`), then `gh pr merge <n> --auto`.
