# Login riaperto dalla cronologia — design breve

Data: 2026-11-29 · Stato: approvato in chat ("vai") · Dimensione: modifica piccola

## Perché

Il 2026-11-29 un accesso CIE su `/verifica` è finito con "State atteso: None". Dai log:

- Il telefono ha riaperto dalla cronologia un vecchio `/OIDC/authorization?...state=MamtyW…`, già usato in un tentativo precedente. In config-api non c'è nessuna `/verifica/start`, mentre SATOSA riceve la stessa richiesta 3 volte.
- L'utente ha rifatto CIE da capo; SATOSA ha emesso il codice, ma config-api non aveva più quello state e ha rifiutato.

Il rifiuto è giusto. Il problema è che l'utente lo scopre solo alla fine, con un messaggio tecnico. Lo stesso succede a qualunque applicativo.

## Obiettivi

- Riconoscere **subito** in `/OIDC/authorization` una richiesta già portata a termine, cioè una per cui SATOSA ha già consegnato un codice all'applicativo.
- In quel caso:
  - mostrare la pagina d'errore del proxy, nelle 5 lingue: "collegamento già usato, torna all'applicativo e accedi di nuovo";
  - offrire il pulsante "Torna all'applicativo";
  - non passare dalla discovery e non chiedere di nuovo l'autenticazione SPID/CIE.
- In `/verifica` e nel test client admin, sostituire "State atteso: None" con un messaggio chiaro.

## Non obiettivi

- Le richieste mai completate (abbandonate a metà) passano: l'applicativo potrebbe ancora accettarle.
- Le ripetizioni della pagina di ritorno di un applicativo non si gestiscono: lì è lo scambio del codice, monouso, a decidere.

## Design

- **Impronta** = `sha256(client_id | state | redirect_uri | code_challenge | nonce)`. Si calcola solo se la richiesta ha `state` **e** almeno uno tra `code_challenge` e `nonce`, che per specifica sono casuali a ogni tentativo. Così un client con `state` fisso e senza PKCE/nonce non viene mai bloccato su un login legittimo.
- **Registrazione**: `OIDCFrontendWithEndSession.handle_authn_response` legge la richiesta originale dallo state SATOSA prima di `super()`. Se `super()` va a buon fine, scrive su Redis `oidc:done:<impronta>` (stesso `db_uri` del frontend, DB 1) con `SET NX` e TTL di 7 giorni.
- **Controllo**: in `handle_authn_request`, prima del filtro scope e di `super()`, se la chiave esiste:
  - log WARNING "richiesta di login già completata (cronologia?)", con il client;
  - pagina `render_proxy_error` con status 400, chiavi `error.oidc.request_reused` e `error.oidc.request_reused.troubleshoot`, senza "Riprova" (`history.back()` riporterebbe al link vecchio).
- **Pulsante "Torna all'applicativo"** (`error.button.back_to_app`): compare solo se la `redirect_uri` della richiesta è **registrata** per quel client. Porta a:
  - `/verifica` per `__spid_verifica__`;
  - `/admin/test-client` per `__admin_test__`;
  - altrimenti alla radice del sito della `redirect_uri` (`scheme://host[:porta]/`).
- **Redis non raggiungibile**: si lascia passare (log WARNING). Il controllo serve all'esperienza utente, non è una difesa di sicurezza: quella resta il controllo dello state dell'applicativo e il codice monouso.
- **Pagina d'errore**: `render_proxy_error` accetta `cancel_url`, `cancel_label` e `hide_retry` opzionali. Il template `spid_login_error.html` usa `cancel_label`, se c'è, al posto di "Annulla".
- **config-api**: quando in `/verifica/callback` e `/admin/test-client/callback` manca lo state in sessione, il messaggio diventa "Sessione di accesso scaduta o collegamento già usato (forse aperto dalla cronologia): ripeti l'accesso". Il codice `state_mismatch` resta. Quando lo state c'è ma è diverso, resta il messaggio tecnico.

## Test

- `config-api/tests/test_oidc_frontend_ext.py` (stub):
  - registrazione dopo una risposta riuscita;
  - blocco di una richiesta riusata;
  - nessun controllo senza PKCE/nonce;
  - Redis giù → si passa;
  - pulsante solo con `redirect_uri` registrata, con le destinazioni di verifica e test client.
- `config-api/tests/test_audit_hardening.py`: messaggio chiaro senza state in sessione.
- Catalogo i18n (`test_i18n_catalog.py`): nuove chiavi in tutte e 5 le lingue.
