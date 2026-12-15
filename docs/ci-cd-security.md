# CI/CD e sicurezza della supply chain

Stato dell'allineamento alla baseline ComunicaPA
(spec: `docs/superpowers/specs/2026-11-03-ci-cd-security-baseline-design.md`).

## Repository

| Controllo | Dove |
|---|---|
| `main` protetto: PR obbligatoria, solo squash, thread risolti, merge queue, required check unico `CI gate` | ruleset "Main Branch" |
| Nessun alert CodeQL nuovo (errori, sicurezza high+) | ruleset, regola `code_scanning` |
| Tag `v*` immutabili salvo admin | ruleset `release-tags` |
| Action consentite solo da elenco, pin per SHA obbligatorio | Settings → Actions |
| CodeQL default setup (suite extended) | Settings → Code security |
| Secret scanning + push protection, Dependabot security updates, segnalazione privata vulnerabilità | Settings → Code security |
| OpenSSF Scorecard settimanale | `scorecard.yml` |
| Proprietari del codice | `.github/CODEOWNERS` |

## Workflow

| Workflow | Quando | Cosa |
|---|---|---|
| `ci-gate.yml` | PR, merge queue | aspetta tutti i run dello stesso SHA; unico required check |
| job `changes` (`ci.yml`, `docker.yml`, `satosa-tests.yml`) | coda | `scripts/ci/changes.py`: coda di sola documentazione (`docs/`, `*.md`) → job pesanti `skipped` (verdi per il gate); errore o dubbio = si esegue tutto |
| `publiccode-validate.yml` | PR (path), coda | parser publiccode + note di rilascio della `softwareVersion` (`scripts/release-notes.sh check-publiccode`) |
| `ci.yml` | PR (path), coda | pytest config-api su SQLite (report HTML di copertura come artifact `coverage-*`, 7 giorni), pip-audit, smoke Alembic su postgres; solo in coda la stessa suite su PostgreSQL (immagine del compose, `TEST_DATABASE_URL`) + `test_postgres_schema.py` (Alembic + ALTER di avvio = modelli, drift noto congelato in `KNOWN_DRIFT`) |
| `satosa-tests.yml` | PR (path), coda | test host + test plugin nel container satosa (solo coda) |
| `spid-e2e.yml` | PR/coda se cambia codice SPID/OIDC o dipendenze/Dockerfile config-api, settimanale (`:latest`) | login SPID end-to-end con spid-saml-check locale (AuthnRequest validata strict da spid-sp-test) |
| `docker.yml` | coda, dispatch | build 3 immagini, smoke, Trivy (soglia assoluta + differenziale vs `:latest`, `scripts/trivy-diff.sh` preso dalla base della coda in `.base`, così la PR non può indebolire il gate che la giudica; `.trivyignore.yaml` resta quello della PR, visibile in review) — senza push |
| `security.yml` | PR, coda, main, giornaliero | dependency-review, Trivy fs (vuln/segreti/misconfig), test autofix |
| `security-autofix.yml` | giornaliero, Security fallito su main | PR di correzione pip HIGH/CRITICAL (SPID/CIE solo revisione manuale; `cryptography` in config-api automatica) |
| `release.yml` | tag `v*`, giornaliero 03:30 UTC, dispatch | rebuild condizionato, push per digest, Trivy differenziale, SBOM, attestazioni (`attest-build-provenance` + `actions/attest` con `sbom-path`; `attest-sbom` è deprecata), firma cosign, note di rilascio obbligatorie sui tag stabili (`docs/releases/vX.Y.Z.md`) e release GitHub con note + digest (job `github-release`), smoke stack con login SPID end-to-end (sempre, anche nei rebuild per patch OS), tag `latest` solo dal tag stabile più alto; pubblica solo da `main` o tag `v*` (altri branch solo `dry_run`) |
| `security-alerts.yml` | giornaliero | issue + fallimento se alert code scanning high/critical aperti |
| `ghcr-cleanup.yml` | settimanale | digest orfani (report, cancellazione con `GHCR_CLEANUP_DELETE`) |
| `tool-version-check.yml` | settimanale (lunedì) | Trivy: PR di aggiornamento (token GitHub App, permesso `workflows`, dopo 30 giorni, mai auto-merge); pip-audit non più qui: lock con hash `scripts/pip-audit/`, aggiornato da Dependabot |
| `upstream-check.yml` | settimanale | issue per nuove release di iam-proxy-italia |
| `agid-cert-check.yml` | giornaliero + PR che toccano il PEM | issue (label `spid-registry`) se il certificato che firma l'aggregato SPID non è più quello pinnato o scade entro 90 giorni |
| `dependabot-automerge.yml` | PR dependabot | auto-merge patch/minor solo se la PR ha solo commit dependabot verificati e file dell'ecosistema aggiornato (altrimenti auto-merge tolto); auto-merge anche per i bump solo-digest delle immagini (stesso tag, ogni riga identica tolto `@sha256:`); revisione manuale per major, cambio tag Python, librerie SPID/CIE (`cryptography` solo fuori da config-api) e `iam-proxy-italia` |
| `requeue-green-prs.yml` | fine CI gate di una PR, ogni ora, dispatch | accoda le PR con auto-merge attivo, check verdi, `CLEAN` ma fuori coda disattivando e riattivando l'auto-merge (`gh pr merge N` con auto-merge già attivo non fa nulla; riattivazione fallita = job rosso) (`scripts/security/requeue.py`, max 1 rientro dopo check falliti); token GitHub App, nessun checkout della PR |
| `scorecard.yml` | settimanale, main | OpenSSF Scorecard |

Ogni workflow: permessi minimi a livello di job, `persist-credentials: false`,
`step-security/harden-runner` (`block`, endpoint consentiti per job; Docker Hub serve i layer da più CDN, vanno consentiti tutti: `production.cloudflare.docker.com`, `production.cloudfront.docker.com`, `docker-images-prod.s3.dualstack.us-east-1.amazonaws.com`), `timeout-minutes`, `concurrency`, tool a versione fissa.

## Dipendenze

- pip: `.in` + lock con hash, install `--require-hashes` (+ `--no-deps` e `pip check` nei Dockerfile).
- `scripts/compile-requirements.sh`: immagini Python per digest (`config-api/Dockerfile`, `scripts/pip-compile/Dockerfile`) e pip-tools da lock con hash (`scripts/pip-compile/requirements.txt`).
- Immagini base e servizi del compose fissati per digest.
- Dependabot giornaliero con cooldown 30 giorni per pip e Actions (60 per le major pip), 14 per docker/compose (patch di sistema delle immagini); security update senza cooldown. `security-autofix.yml`: HIGH/CRITICAL dopo 48 h, LOW/MEDIUM dopo 30 giorni.
- pip-audit dei workflow da lock con hash (`scripts/pip-audit/requirements.txt`), installato in un venv del job.

## Immagini e runtime

- Firma cosign keyless, attestazioni provenance e SBOM CycloneDX su ogni immagine pubblicata.
- Container non-root, `cap_drop: ALL`, `no-new-privileges`, filesystem read-only.
- `VERIFY_IMAGES` (default `true`): lo stack parte solo con firme valide di `release.yml`.
- Verifica manuale e rollback: `docs/deployment.md`.

## Aperto

- Librerie SPID/CIE e immagine base iam-proxy-italia: revisione manuale, per scelta (non
  si automatizza: vedi CLAUDE.md, checklist aggiornamento immagine base).
- Approvazioni obbligatorie in review: oggi 0 (un solo maintainer); CODEOWNERS pronto.
