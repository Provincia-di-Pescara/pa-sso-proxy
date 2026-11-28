# Redesign pagina di scelta accesso (discovery) — design

Data: 2026-11-28 · Stato: da approvare · Dimensione: modifica piccola (2 file + catalogo i18n)

## Perché

Con i 4 sistemi attivi (SPID, CIE, IT-Wallet, eIDAS) la discovery (`satosa/public/static/disco.html` + `sso/sso.css`) è scomoda:

- **Mobile.** Le tab vanno su due righe (2x2) e sembrano una griglia di pulsanti. Il pulsante "Entra con …" finisce in fondo allo schermo, sotto 6 righe di descrizione e 3 link. La barra PA occupa due righe. Logo e nome dell'ente sono impilati.
- **Desktop.** Quattro tab ci stanno appena. Le icone sono incoerenti (SPID senza riquadro, gli altri con il riquadro navy). Il testo descrittivo occupa la maggior parte della scheda.
- **Passaggi.** Servono 2 clic per entrare (tab, poi pulsante) e 3 con SPID.

Il layout mobile e quello desktop sono quasi due pagine diverse. Va bene così: la scelta è dell'utente.

## Obiettivi

- I 4 sistemi sono **alla pari**: nessuno in primo piano.
- **Mobile (< 768 px)**: pila di pulsanti, un clic per entrare. Tutti e 4 si vedono senza scorrere a 375×812.
- **Desktop (≥ 768 px)**: selettore **a segmenti**. È una barra grigia con 4 scelte su una riga (logo piccolo e nome); la scelta attiva è una pillola bianca. Sotto c'è il pannello del sistema scelto.
- Le descrizioni sono più brevi. Su mobile stanno dentro "Cos'è …?", che si apre sul posto.

## Non obiettivi

- Nessun cambio di logica:
  - la tab va mostrata solo se `login_url` è configurato;
  - con persona giuridica (`legal_entity=1`) resta solo SPID;
  - IT-Wallet `test_only` resta visibile solo con `verifica=1`;
  - lingua e catalogo i18n restano come sono;
  - la lista dei gestori SPID viene mescolata e filtra quelli di test.
- Nessun cambio alla pagina d'errore e a `/verifica`.
- L'ultima scelta non viene ricordata tra una visita e l'altra.

## Anti-obiettivi

- Rompere il comportamento server-side o gli URL di login.
- Introdurre script, font o immagini esterni. Font e asset restano locali, e `test_no_external_fonts` deve restare verde.

## Approcci considerati

1. **Pila di pulsanti ovunque.** Scartata per il desktop: l'utente vuole un selettore.
2. **Tab attuali sistemate.** Scartate: "i tab non mi convincono".
3. **Desktop: segmenti / riquadri / elenco laterale.** Ho fatto un mockup di tutte e tre. **Scelta dell'utente: segmenti.** Mobile: pila di pulsanti, approvata dal mockup.

Si scrive un solo DOM e il CSS cambia l'impaginazione con il breakpoint a 768 px. Ogni testo compare una volta sola, e la logica JS di visibilità resta unica.

## Design

```
DESKTOP ≥768                              MOBILE <768
[ente: logo sopra, nome sotto]           [logo][Provincia di Pescara]
┌──────────── scheda 560px ───────────┐  Accesso ai servizi
│ ACCESSO AI SERVIZI                  │  Entra nell'area riservata
│ Entra nell'area riservata           │  Scegli come vuoi accedere.
│ Scegli come vuoi accedere.          │  [● Entra con SPID        ▾]
│ ┌─grigio─────────────────────────┐  │  › Cos'è SPID?
│ │[●SPID] [CIE] [IT-Wallet] [eIDAS]│  │  [CIE Entra con CIE        ]
│ └────────────────────────────────┘  │  › Cos'è la CIE?
│ Descrizione breve (2 righe)         │  [IT  Entra con IT-Wallet  ]
│ Link · Link · Link                  │  › Cos'è IT-Wallet?
│ [● Entra con SPID             ▾]    │  [EU  Entra con eIDAS      ]
│   griglia gestori 3 colonne         │  › Cos'è eIDAS?
│ ─────────── logo SPID·AgID ──────── │  ── loghi SPID·AgID  Ministero ──
└─────────────────────────────────────┘
```

**Markup.** I contenitori dei metodi restano `panel-<nome>`, le tab `tab-<nome>` e i pulsanti `*-login-btn` / `spid-toggle`. Così `test_disco_itwallet.py` e l'asset check di `smoke-stack.sh` restano validi. Ogni pannello contiene, in ordine nel DOM:

1. il pulsante "Entra con …" (`mth-btn`);
2. per SPID, il pannello dei gestori;
3. il bottone "Cos'è …?" (`aria-expanded`);
4. il blocco info (descrizione + link, `hidden`).

**Pulsanti metodo.**
- Struttura: altezza 52 px, riquadro logo di 52 px a sinistra con separatore, testo centrato, chevron solo su SPID.
- Colori: **tutti blu `#06c`**, hover `#004d99`, focus visibile.
- I loghi restano quelli di oggi (`spid-ico-circle-bb.svg`, `cie_white.svg`, `it-wallet-mark-white.svg`, `ficep-it-eidas-ybw.svg`).

**Mobile.**
- La barra segmenti è nascosta e tutti i pannelli visibili sono in pila (gap 16 px).
- "Cos'è …?" apre o chiude il blocco info.
- La griglia gestori è a 2 colonne sotto i 480 px.
- Intestazione ente in riga: logo di 40 px accanto al nome.
- Sotto i 480 px la barra PA mostra solo "Sito ufficiale": il resto è in uno span nascosto, e la frase intera resta come chiave i18n.
- I loghi istituzionali (SPID·AgID, Ministero) sono tutti su una riga in fondo alla scheda.

**Desktop.**
- Barra segmenti: sfondo `--bg-2`, raggio 10 px, padding 4 px. Ogni segmento è alto 48 px, con logo di 28 px in un riquadro (grigio, blu se attivo) e il nome. Segmento attivo: sfondo bianco e ombra leggera.
- Si vede solo il pannello scelto. Il blocco info è sempre visibile **sopra** il pulsante (ordine CSS), e "Cos'è …?" è nascosto.
- In fondo c'è solo il logo istituzionale del sistema scelto.
- **Con un solo sistema visibile** (per esempio persona giuridica) la barra segmenti è nascosta e si vede direttamente il pannello.

**Accessibilità.**
- `role="tablist"/"tab"/"tabpanel"` e `aria-selected` sui segmenti desktop. Su mobile i segmenti sono `display:none`, quindi fuori dall'albero di accessibilità, e i pannelli sono sezioni normali.
- Frecce sinistra/destra tra i segmenti (roving tabindex).
- "Cos'è …?" usa `aria-expanded` / `aria-controls`.
- Il pannello non selezionato è nascosto solo nel layout desktop, così su mobile tutti restano raggiungibili.

**i18n.** Le nuove chiavi vanno in tutti e 5 i JSON (`test_i18n_catalog.py`):
- `disco.lead` accorciato ("Scegli come vuoi accedere.");
- descrizioni brevi `disco.<sistema>.description(_html)` riscritte;
- `disco.<sistema>.what_is` ("Cos'è SPID?" …);
- `common.gov_site_short` ("Sito ufficiale").

Le chiavi rimaste inutilizzate si tolgono, così il catalogo non contiene chiavi morte.

## Lasciato a chi implementa

- Nomi delle classi CSS e organizzazione di `sso.css`. Le regole delle tab vecchie, ormai inutili, si possono togliere.
- Il JS di selezione tab può restare `ssoTab(name)` (oggi gli `onclick` inline sono consentiti: la discovery non ha la CSP di `/admin`).
- Verifica: screenshot a 1280, 768, 680 e 375 px, con 4 sistemi, con persona giuridica (solo SPID) e con 2 sistemi. Poi i test `satosa/tests` (catalogo i18n, disco IT-Wallet) e `test_csp_templates.py`.

## Scelte mie (da controllare)

- Colore unico `#06c` per tutti e 4 i pulsanti: la CIE non è più navy.
- Testi brevi delle descrizioni. Le versioni nei mockup sono una bozza: la traduzione in en/fr/de/es la faccio io.
- Breakpoint a 768 px, lo stesso del footer.
- Barra segmenti nascosta quando c'è un solo sistema.
