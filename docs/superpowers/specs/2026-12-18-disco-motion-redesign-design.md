# Discovery "moderna": tessere, pannello dal basso, micro-interazioni — design

Data: 2026-12-18 · Stato: approvato · Dimensione: progetto (disco.html riscritta in buona parte, sso.css, loghi IdP locali, test)

Mock di riferimento (non nel repo, cartella ignorata): `.superpowers/brainstorm/1598-1797613990/content/all-morph-v3.html`. Contiene mobile B, desktop D1, loghi reali, selettore lingua, elastico e tutti i metodi che si allargano dalla propria tessera. Se mock e spec divergono, **vale lo spec**. Le direzioni scartate sono in `mobile-directions.html` e `b-refined.html` nella stessa cartella. Il mock mostra ancora D2 per confronto: D2 è scartata.

## Perché

La discovery è la prima cosa del proxy che il cittadino vede e tocca. L'obiettivo dichiarato dall'utente è "essere il top": la pagina deve sembrare un prodotto di prima fascia, non un modulo PA. Al mobile di oggi l'utente non tiene: quattro pulsanti a tutta larghezza, ognuno con il suo "Cos'è?", fanno una colonna lunga da scorrere. E quando SPID si apre, la lista spinge giù gli altri metodi.

Come riferimento per le micro-interazioni l'utente ha dato 10 regole UI/UX (pulse di conferma, espansione dello stesso elemento, crossfade icone con blur, rubber band, reveal con maschera, sfondo che arretra, frequenza d'uso, Fitts, Hick, soglia di Doherty). Si applicano dove servono alla pagina vera, non come demo.

## Obiettivi

- **Mobile (< 768 px), direzione B:**
  - i metodi sono **tessere 2×2 della stessa dimensione**, così SPID e CIE hanno pari evidenza;
  - tutti i metodi stanno sopra la piega a 375×812;
  - SPID apre un **pannello dal basso** con i gestori, che **nasce dalla tessera SPID**: parte dal suo rettangolo e si allarga fino alla forma finale; alla chiusura ci ritorna;
  - "Non sai quale scegliere?" apre un pannello con le descrizioni dei metodi.
- **Desktop (≥ 768 px), direzione D1:**
  - **stesse tessere**, su 4 colonne dentro la scheda;
  - SPID apre una **finestra centrata** che nasce dalla tessera SPID (stesso morph del mobile), con lo sfondo attenuato;
  - un solo DOM per entrambi: il breakpoint cambia solo l'impaginazione di tessere e contenitore (pannello dal basso o finestra).
- **CIE / IT-Wallet / eIDAS si allargano come SPID** (richiesta dell'utente). Al click la tessera fa lo stesso morph verso il pannello (mobile) o la finestra (desktop), che mostra:
  - logo grande con ✓ che si disegna;
  - "Entra con <metodo>", **"Apertura in corso…"** e "Ti stiamo portando al sito di <metodo>";
  - una barra di avanzamento indeterminata.

  La navigazione (`location.assign(login_url)`) parte **subito**, insieme al morph: il browser tiene la pagina visibile finché la nuova non disegna, quindi l'animazione occupa l'attesa di rete senza aggiungere ritardo. Il pannello non ha ✕ (la navigazione è già partita).
- **Feedback immediato (< 100 ms) sul gestore SPID cliccato**, senza notifiche separate (scelta dell'utente):
  - è la tessera stessa a reagire: pulse, bordo verde, ✓ che si disegna, barra di avanzamento sul bordo inferiore;
  - le altre si spengono (Doherty, #1, #10);
  - la navigazione parte subito.
- **Gestori con i loghi ufficiali, serviti dal proxy**: niente richieste a `cdn.jsdelivr.net` dal browser del cittadino (GDPR, come i font).
- **Animazioni curate:**
  - ingresso della pagina con rivelazione a maschera (#5);
  - pagina che arretra e si attenua quando il pannello o la finestra sono aperti (#6);
  - resistenza elastica trascinando il pannello verso l'alto (#4);
  - **elastico ai bordi di ogni area che scorre dentro la pagina** (lista gestori, pannello di aiuto), con rotella/trackpad e con il dito (#4). Lo scroll della pagina intera resta nativo: iOS ha già il bounce, Android lo stretch. Un elastico in JS sulla pagina dirotterebbe lo scroll del browser (doppio rimbalzo su iOS, scatti, zoom e lettori di schermo);
  - **selettore lingua animato**: un pulsante `IT ▾` al posto del `<select>` nativo, che non si può animare. Il menu si apre scalando dall'angolo del pulsante, le voci entrano a cascata e la lingua attiva ha il ✓. Al cambio i testi della pagina passano in dissolvenza sfocata invece di cambiare di colpo;
  - le icone (✓, chevron) entrano con crossfade, scala e blur (#3).

## Non obiettivi

Nessun cambio di logica lato server né del contratto con il JS di oggi:

- un metodo si vede solo con `login_url` in `eid-<lang>.json` (`ssoEnable`);
- `legal_entity=1` mostra solo SPID;
- IT-Wallet `test_only` si vede solo con `verifica=1`;
- gli IdP con `"test": true` si vedono solo con `verifica=1`;
- l'ordine dei gestori resta casuale (`ssoShuffle`);
- precedenza della lingua e catalogo i18n invariati, salvo le chiavi nuove;
- URL di login identici (`DISCO_EP?entityID=…&return=…`).

Restano fuori anche:

- pagine di errore, QR IT-Wallet, `/verifica` e WebUI admin: non vengono ridisegnate. `sso.css` è condiviso, quindi devono solo restare uguali;
- intestazione (barra PA, ente) e footer: restano, rifiniti solo per coerenza.

## Anti-obiettivi (fallimento anche se "funziona")

- **Gestore sbagliato per errore.** Doppio click su SPID che colpisce un gestore appena comparso, oppure tessere in movimento durante l'ingresso. Timore esplicito dell'utente.
- **Neutralità dei gestori rotta.** Niente "usato l'ultima volta", niente gestore in evidenza: le regole AgID vogliono ordine casuale. Proposta scartata dall'utente per questo motivo.
- **Tasto indietro di Android che fa uscire dalla pagina** invece di chiudere il pannello.
- Animazioni che ignorano `prefers-reduced-motion`, o che rallentano chi naviga da tastiera.
- Script, font o immagini da domini esterni. CSP rotta da JS inline nuovo: oggi la disco ha già uno `<script>` inline, e non se ne aggiungono altri fuori da quel blocco.
- Librerie di animazione: niente dipendenze, solo CSS e JS vanilla come oggi.

## Approcci considerati

Mobile (mock `mobile-directions.html`):

- **A. Si apre sul posto.** La struttura di oggi con card al posto dei pulsanti; SPID si allarga nella stessa card. Rischio minimo, ma la colonna resta lunga e l'apertura spinge giù il resto.
- **B. Tessere 2×2 + pannello dal basso.** Gesto nativo delle app, gestori nella zona del pollice; sfondo che arretra ed elastico vengono dal pannello stesso. **Scelta dell'utente.**
- **C. La tessera diventa schermo.** Tessere a colori pieni che si espandono a tutto schermo. Massimo impatto, ma si allontana dallo stile .italia ed è fragile col tasto indietro.

Desktop (mock `b-refined.html`):

- **D1. Stesse tessere, finestra centrata.** Una sola grammatica per mobile e desktop, meno codice e meno casi. **Scelta dell'utente**, dopo il mock con i loghi reali e le correzioni anti-errore.
- **D2. Selettore a segmenti di oggi, rifinito** (pillola che scorre, SPID che si apre sul posto). Scartata: mobile e desktop resterebbero due prodotti diversi.

Loghi (decisione mia, da confermare in revisione):

- **Inclusi nell'immagine satosa (scelta).** I file SVG ufficiali `spid-idp-*.svg` di `italia/spid-sp-access-button` (codice EUPL 1.2; i loghi sono marchi registrati dei gestori) stanno nell'immagine a versione fissa, in `satosa/public/static/spid/idp/`. La disco ricava il nome del file dal `logo_uri` del registro e usa la copia locale; nome sconosciuto → tessera con il nome testuale.
- Scaricati a runtime da config-api: scartata. Si servirebbe dalla nostra origine un SVG non fidato (rischio XSS se aperto direttamente) e un download in più da validare.
- Lasciati su jsDelivr: scartata per il GDPR.

## Design

### Struttura (un DOM, due impaginazioni)

```
MOBILE <768                               DESKTOP ≥768
[barra PA]                                [barra PA]
[logo] Comune di Esempio                       [logo] Comune di Esempio
ACCESSO AI SERVIZI                        ┌───────── scheda ~560 ─────────┐
Entra nell'area riservata                 │ ACCESSO AI SERVIZI            │
Scegli come vuoi identificarti.           │ Entra nell'area riservata     │
[▦ Stai accedendo a  App]                 │ [▦ Stai accedendo a  App]     │
┌──────────┐┌──────────┐                  │ [SPID][CIE][IT-W][eIDAS]      │
│ SPID     ││ CIE      │                  │ Non sai quale scegliere? ›    │
└──────────┘└──────────┘                  └───────────────────────────────┘
┌──────────┐┌──────────┐                  SPID → finestra centrata 460 px,
│ IT-Wallet││ eIDAS    │                  3 colonne di loghi, ricerca, ✕
└──────────┘└──────────┘
Non sai quale scegliere? ›                SPID → pannello dal basso, max 84%
[loghi istituzionali]                     dell'altezza, maniglia, ricerca, ✕
```

- **Tessera di metodo:** `<button>` per SPID e per "Ti aiutiamo"; `<a href=login_url>` per CIE / IT-Wallet / eIDAS. Contiene icona ufficiale nel riquadro colorato, nome e una riga di sottotitolo (chiave i18n nuova).
- **Numero di tessere:**
  - 4 → griglia 2×2 (mobile) o 1×4 (desktop);
  - 3 → su mobile la terza diventa larga quanto la riga, su desktop 1×3;
  - 2 → una riga.
- **Un solo metodo** (incluso `legal_entity=1`): niente tessere. Pulsante SPID largo più l'avviso giallo persona giuridica, che c'è già; il pulsante apre il pannello o la finestra dei gestori.
- **Pannello dei gestori** (pannello dal basso su mobile, finestra su desktop: stesso elemento, classe/breakpoint diversi):
  - titolo, sottotitolo, ✕, campo "Cerca il gestore", griglia a 3 colonne;
  - link "Non hai SPID?" e "Serve aiuto?" (oggi nel pannello "Cos'è SPID?").
- **Pannello di aiuto** ("Non sai quale scegliere?"):
  - un blocco per ogni metodo **visibile**, con le descrizioni e i link ufficiali di oggi;
  - riusa le chiavi `disco.*.description*`, `more_info`, `get`, `help`;
  - sostituisce i "Cos'è …?" e la descrizione sempre visibile del desktop.
- **Tessera gestore:**
  - solo logo, alta 72 px, 3 colonne con 10 px di spazio, nome in `aria-label` / `alt`;
  - senza logo locale: nome in testo;
  - logo molto largo (es. TeamSystem): regola CSS per quel file (es. `max-height` maggiore) da definire in fase di implementazione.
- **Ricerca:** filtra per `organization_name` (senza distinzione maiuscole/minuscole, contiene) e non riordina. "Nessun gestore con questo nome" se il risultato è vuoto. Visibile solo con più di 8 gestori.

### Movimento (token in `sso.css`, tutti annullati da `prefers-reduced-motion: reduce`)

| Momento | Effetto | Durata indicativa |
|---|---|---|
| Caricamento pagina | rivelazione a cascata con `clip-path` + translateY 10 px su intestazione e testi; **le tessere di metodo solo `clip-path` + opacità, senza spostamento**, e cliccabili subito | 600–700 ms, 70 ms tra un elemento e l'altro |
| Pressione su tessera/pulsante | `scale(.96–.98)` | 120 ms |
| Apertura pannello (mobile) | **morph dalla tessera SPID**: il pannello è già nella posizione finale e `clip-path: inset(…)` passa dal rettangolo della tessera (angoli 20 px) alla forma finale; la tessera sparisce finché il pannello è aperto; il contenuto entra in dissolvenza con 180 ms di ritardo. Pagina `scale(.93)`, angoli arrotondati, saturazione ridotta; velo scuro. Il rettangolo della tessera si misura a pagina **non** arretrata, così il morph di chiusura rientra esattamente | 500 ms, ease-out forte |
| Apertura finestra (desktop) | stesso morph dalla tessera SPID; pagina `scale(.97)`; velo + `blur(2px)` | 450 ms |
| Chiusura pannello/finestra | morph inverso verso la tessera, anche se il pannello era trascinato (prima `--dy` torna a 0) | 450–500 ms |
| Tessera fuori dal pannello | se la tessera sta sopra o sotto il rettangolo finale (pannello CIE basso, finestra centrata), il pannello **parte spostato** verticalmente fin sopra la tessera (`--dy` mobile, `--sy` desktop) e scivola in posizione mentre si allarga: il morph parte sempre dalla tessera intera | come sopra |
| Menu lingua | `scale(.85→1)` + dissolvenza + blur dall'angolo in alto a destra; voci a cascata (35 ms); ✓ con scala e blur | 300 ms |
| Cambio lingua | i testi `data-i18n` escono (opacità 0, `blur(4px)`, 3 px in basso), si sostituiscono, rientrano | ~170 ms + 170 ms |
| Oltre il bordo di uno scroll interno | spostamento del contenuto con la proprietà CSS `translate` (non `transform`: le animazioni d'ingresso con `fill: forwards` bloccherebbero il `transform` e alcuni blocchi resterebbero fermi) `sign(d)·|d|^0.7·1.6`, massimo ~220 px di spinta; al rilascio (o 110 ms dopo l'ultimo evento rotella) ritorno con molla | 600 ms molla |
| Gestori nel pannello | **solo dissolvenza**, nessuno spostamento, 28 ms tra un gestore e l'altro | 450 ms |
| Trascinamento pannello | segue il dito; verso l'alto resistenza `-(d^0.6)*1.4`; rilascio > 110 px → chiude, altrimenti ritorno con molla | 550 ms molla |
| Click su gestore SPID | **solo sul tasto cliccato**: pulse elastico 1→1.06→1, bordo verde con alone; ✓ con scala da 0, blur 4→0 e tratto disegnato (`stroke-dashoffset`); barra indeterminata sul bordo inferiore finché la pagina non cambia. Le altre opacità .35. Nessuna notifica separata | feedback < 100 ms |
| Frecce/Tab da tastiera | focus e selezione **istantanei** (#7) | 0 ms |

### Correzioni anti-errore (anti-obiettivo 1)

- **Blocco click 400 ms** dopo l'apertura di pannello/finestra (`pointer-events: none` sulla griglia, poi rimosso). Verificato nel mock: un doppio click su SPID non fa partire nessun gestore.
- **Gestori fermi** durante l'ingresso: si anima solo l'opacità.
- **Un solo invio:** dopo il primo click su un gestore la griglia è `busy`, gli altri click sono ignorati.
- **Navigazione dopo il feedback:** si mostra prima il ✓ e poi si naviga (`requestAnimationFrame` doppio, poi `location.assign`), così il cittadino vede che il click è stato preso. Niente ritardi artificiali: l'"Annulla" è stato scartato perché costerebbe ~700 ms a ogni login per tutti.
- **Ritorno dalla pagina dell'IdP** (bfcache, evento `pageshow` con `persisted`): si toglie lo stato `busy`/✓ e si chiude senza animazione l'eventuale pannello "Apertura in corso…", altrimenti la pagina resta bloccata.

### Avvio e caricamento dei metodi

- I metodi oltre a SPID arrivano da `eid-<lang>.json` (`ssoEnable`). Lo spazio delle tessere resta vuoto, senza scheletri, finché il JSON non arriva o non scade il timeout (1500 ms): poi la griglia si compone **una sola volta** e parte la sua rivelazione. Così le tessere non si riorganizzano sotto il dito.
- Fetch fallito o in timeout: solo SPID, come oggi. Un JSON arrivato dopo il timeout viene ignorato fino al prossimo caricamento.
- Ordine dei gestori: **nuovo rimescolamento a ogni apertura del pannello** (oggi uno per caricamento, `_idpsLoaded`). Il fetch di `spid-idps-default.json` resta uno solo per caricamento.

### Accessibilità e navigazione

- Pannello e finestra sono `role="dialog" aria-modal="true" aria-labelledby`:
  - all'apertura il focus va alla ricerca (desktop) o al ✕ (mobile);
  - il focus resta dentro, e alla chiusura torna alla tessera che li ha aperti;
  - Esc chiude.
- **Tasto indietro:** all'apertura `history.pushState({sheet:1})`, `popstate` chiude; chiusure con ✕ / velo / Esc / trascinamento → `history.back()` per non lasciare voci in più nella cronologia.
- Il trascinamento parte **solo dalla maniglia**. Dentro il pannello si scorre normalmente, `overscroll-behavior: contain`.
- Tessere gestore `<a>` vere, con `href` di login: funzionano senza JS di animazione, con il tasto centrale e con "apri in nuova scheda". Il feedback è un miglioramento sopra il link, non un sostituto.
- Menu lingua: pattern ARIA listbox (`aria-haspopup="listbox"`, `aria-expanded`, `role="option"`, `aria-selected`). Frecce su/giù, Invio, Esc; focus che torna al pulsante. Stesso cookie `sso_lang` e stesso ricaricamento dei testi di `ssoApplyI18n` di oggi.
- Focus visibile `3px #ffb400` come oggi. Contrasti AA. Niente informazioni affidate solo al colore.
- `prefers-reduced-motion: reduce`: tutte le durate a ~0; il pannello appare senza scorrimento, il velo resta.

### i18n

Chiavi nuove in tutti e 5 i JSON (`test_i18n_catalog.py`):

- sottotitoli delle tessere;
- "Non sai quale scegliere?" / "Ti aiutiamo";
- titolo del pannello di aiuto;
- "Cerca il gestore", "Nessun gestore con questo nome";
- "Apertura in corso…" (sottotitolo della tessera di metodo cliccata; per i lettori di schermo un `aria-live="polite"` nascosto annuncia "Ti portiamo su {name}");
- "Chiudi".

Le chiavi non più usate dai "Cos'è …?" (`what_is`) si tolgono se nessun altro le usa.

### Loghi locali

- File in `satosa/public/static/spid/idp/`, da `italia/spid-sp-access-button` `src/production/img/` al commit `66b165b8b8390209cef767f9475391d3e5f3b15e` (2025-11-05), con il `LICENSE.md` upstream accanto (codice EUPL 1.2, loghi marchi registrati dei gestori). **Usati così come sono**: niente ricolorazioni, solo CSS per le dimensioni. I 12 elencati dal registro AgID il 2026-12-18:

  | File | entity_id |
  |---|---|
  | `spid-idp-arubaid.svg` | `https://loginspid.aruba.it` |
  | `spid-idp-etnaid.svg` | `https://id.eht.eu` |
  | `spid-idp-infocamereid.svg` | `https://loginspid.infocamere.it` |
  | `spid-idp-infocertid.svg` | `https://identity.infocert.it` |
  | `spid-idp-intesigroupspid.svg` | `https://idp.intesigroup.com` |
  | `spid-idp-lepidaid.svg` | `https://id.lepida.it/idp/shibboleth` |
  | `spid-idp-namirialid.svg` | `https://idp.namirialtsp.com/idp` |
  | `spid-idp-posteid.svg` | `https://posteid.poste.it` |
  | `spid-idp-sielteid.svg` | `https://identity.sieltecloud.it` |
  | `spid-idp-spiditalia.svg` | `https://spid.register.it` |
  | `spid-idp-teamsystemid.svg` | `https://spid.teamsystem.com/idp` |
  | `spid-idp-timid.svg` | `https://login.id.tim.it/affwebservices/public/saml2sso` |

- Nella disco, una mappa nel JS fa da lista nota: prima per `entity_id` (copre anche la lista di fallback del generatore, che ha `logo_uri: ""`), poi per basename di `logo_uri`. Trovato → `/static/spid/idp/<file>`; altrimenti tessera con il nome in testo. Un `logo_uri` già locale (`/static/...`, demo/validator) si usa così com'è; un URL esterno sconosciuto non si carica mai.
- config-api non cambia.
- Aggiornare il CLAUDE.md: un gestore nuovo nel registro compare con il nome in testo finché il suo logo non viene aggiunto al repo.

## Test e verifica

- Riscrivere `satosa/tests/test_disco_layout.py` sulla struttura nuova:
  - tessere presenti per i 4 metodi;
  - pannelli opzionali nascosti finché non abilitati;
  - dialog con `role`/`aria-modal`;
  - nessuna URL esterna per i loghi;
  - breakpoint 768;
  - `prefers-reduced-motion` presente nel CSS.
- Test nuovi:
  - nessun `cdn.jsdelivr.net` né host esterno in `disco.html`/`sso.css`;
  - ogni file della mappa loghi esiste in `static/spid/idp/`;
  - il menu lingua ha i ruoli ARIA.
- `test_disco_itwallet.py` deve restare verde, adattato ai selettori nuovi.
- Screenshot desktop e 375 px (regola del CLAUDE.md) per: 4 / 3 / 1 metodo, `legal_entity=1`, `verifica=1` con IdP di test, pannello aperto, tasto in caricamento.
- Prova manuale: tasto indietro con pannello aperto (Android o emulazione), ritorno dall'IdP con indietro (bfcache), tastiera completa, riduci movimento.
- `/verifica`, pagina errore e QR IT-Wallet: screenshot prima/dopo, nessuna differenza attesa salvo i token condivisi.

## Lasciato a chi implementa

- Curve e durate esatte, nei limiti della tabella.
- Come ottenere 1×4 / 1×3 su desktop (grid `auto-fit` o classi per numero di metodi).
- Se il pannello di aiuto su desktop usa la stessa finestra o una variante più stretta.
- Regola CSS per i loghi molto larghi.
- Pulizia degli asset rotti in `.claude/design/assets/idp/`: SVG senza stili, non usati. Proposta: eliminarli.

## Rilascio

Decisione dell'utente (2026-12-18): **niente pre-release `-rc`**. Bump di versione con le note in `docs/releases/` nella stessa PR, poi tag normale, che va direttamente in produzione (`:latest`). Rientro: redeploy del tag precedente da Portainer. Le prove su Android, sul tasto indietro e sulla bfcache dietro nginx si fanno sullo stack locale prima del tag.
