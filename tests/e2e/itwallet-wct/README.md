# e2e IT-Wallet col wallet-conformance-test (in attesa, NON in CI)

Prova del verifier IT-Wallet (`/OpenID4VP`) con
[pagopa/wallet-conformance-test](https://github.com/pagopa/wallet-conformance-test)
(wct), che usa le stesse librerie del wallet IO (`@pagopa/io-wallet-*`). Spike del
2026-12-15: ha trovato i problemi corretti nella v1.1.3 (#237).

**Stato:** con il tool 1.2.2 l'happy flow `test:presentation` si ferma su
`credential status list is missing`: la PID finta non ha `status`. Le specifiche
1.4.7 lo chiedono solo per credenziali long-lived e la PID vale 24 h, quindi è
pyeudiw a essere più severo delle specifiche. Con wct PR #260 + la nostra
peppelinux/wallet-conformance-test#1 e pyeudiw con la PR #576 l'happy flow
passa (2026-12-22: 35 passed, 0 failed, 7 skipped). Va in CI quando le
correzioni sono rilasciate (vedi "Upstream").

## Come si lancia

1. Immagine del tool. Quella pubblicata su GHCR non parte (manca `pnpm build`,
   wct #259): se ne costruisce una locale.

   ```bash
   docker build -t wct-local - <<'EOF2'
   FROM ghcr.io/pagopa/wallet-conformance-test@sha256:c009a864b78f9b5bd98314663710b815c17342ad38ef261328a3e358dbeed020
   USER root
   RUN pnpm build && chown -R node:node dist
   EOF2
   ```

2. Immagini dello stack: `docker compose build` dalla root del repo (o
   `SATOSA_IMAGE=… CONFIG_API_IMAGE=… NGINX_IMAGE=…`).
3. `bash tests/e2e/itwallet-wct/run.sh` (anche da Git Bash su Windows:
   funziona così com'è). Spegnere con
   `docker compose -p wct --env-file tests/e2e/itwallet-wct/.env.wct -f docker-compose.yaml -f tests/e2e/itwallet-wct/docker-compose.override.yaml down -v`.

## Come funziona

- `tls_init.py`: un solo certificato self-signed (CA:true) per `localhost`, i tre
  server del tool (`trust-anchor`/`wallet-provider`/`credential-issuer.wct.example.org`)
  e il TA di test. Uno solo perché il tool sostituisce lo store CA di Node
  (`tests/setup-tls.ts`): una CA separata non la vede (wct PR #261).
- `tls-front` (nginx): HTTPS su 443 davanti allo stack e ai server del tool, con
  gli alias di rete di quei nomi. Il tool gira in `--network container:<tls-front>`,
  quindi `https://localhost` è il proxy.
- `rp_ta.py`: trust anchor minimo al posto di IPZS, emette lo statement subordinato
  del verifier (`authority_hint_url`). Il TA del tool resta `trust_anchor_url`
  (issuer della PID), senza JWKS: le chiavi le legge `ItWalletFederationHandler`.
- `authorize.mjs`: `authorize_request_script` del tool, passa da `/verifica` e
  `/Saml2/disco?entityID=wallet` e stampa l'URL `haip-vp://` della sessione.
- `patch_dcql.py`: unica modifica allo YAML generato, aggiunge `urn:eudi:pid:it:1`
  al DCQL perché il tool presenta solo una PID (wct #262). Il nostro DCQL chiede
  l'IT-Wallet ID: la PID 1.4.7 non ha `tax_id_code`.
- satosa con `SSL_CERT_FILE`/`REQUESTS_CA_BUNDLE` sul certificato di test.

## Upstream

| Dove | Cosa | Effetto qui |
| --- | --- | --- |
| wct #259 | immagine GHCR senza `dist/` | build locale (sopra) |
| wct PR #261 | `setup-tls.ts` scarta `NODE_EXTRA_CA_CERTS` | certificato unico |
| wct #214 (commento) | PID finta senza `status` (1.4.7: facoltativo se short-lived) | **blocca l'happy flow** finché pyeudiw lo chiede sempre: pyeudiw PR #576 |
| wct PR #260 + peppelinux/wallet-conformance-test#1 | `vp_token` come stringa, RPR-13 in cross-device | con #260 senza la #1 l'happy flow si ferma su `response-uri` |
| wct #262 | solo PID mockata, niente IT-Wallet ID | `patch_dcql.py` |
| wct #243 (commento) | `request_uri` senza sessione | risolto da noi (`?state=`) |
| wct #257 | `iss` col prefisso blocca i test | risolto da noi (v1.1.3) |
| pyeudiw #571 (PR #574, in `dev`) | `http_get_async` modifica `httpc_params` | rimedio in `itwallet_backend.py`, da togliere: PR #243 |
| pyeudiw #572 (PR #575, in `main`) | TA senza JWKS fallisce sempre | `ItWalletFederationHandler`, da togliere: PR #243 |
| pyeudiw (nessuna issue, vedi wct #243) | `request_uri` senza `state` | `_request_uri_with_state` |

Quando una correzione arriva in una release che usiamo (pyeudiw passa
dall'immagine base iam-proxy-italia, aggiornamento manuale) togliere il rimedio
corrispondente da `satosa/plugins/itwallet_backend.py` e i suoi test.

## Per la CI

Quando wct ha l'IT-Wallet ID (e #260 con la #1) e pyeudiw non chiede `status` alle short-lived (#576): job in merge queue come
`spid-e2e.yml` (immagine wct per digest, endpoint harden-runner del registry),
togliere `patch_dcql.py`, fallire se l'happy flow non passa.
