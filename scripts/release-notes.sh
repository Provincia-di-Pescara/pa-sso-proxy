#!/usr/bin/env bash
# Note di rilascio: docs/releases/<versione>.md, scritte a mano nella PR che alza
# softwareVersion in publiccode.yml (modello: docs/releases/README.md).
# release.yml le richiede prima di costruire un tag stabile e le pubblica come
# release GitHub con i digest firmati: chi aggiorna la produzione legge cosa è
# cambiato, e in particolare cosa cambia per la sicurezza (OpenSSF Baseline
# OSPS-BR-04.01). Preso da ComunicaPA/UtenzePA.
#
#   scripts/release-notes.sh check vX.Y.Z        file presente, sezioni obbligatorie
#   scripts/release-notes.sh check-publiccode    come sopra, per la softwareVersion di publiccode.yml
#   scripts/release-notes.sh body vX.Y.Z <dir>   testo della release GitHub (note + digest <dir>/<immagine>)
set -euo pipefail

IMAGES=(satosa config-api nginx)
IMAGE_BASE=${IMAGE_BASE:-ghcr.io/provincia-di-pescara/pa-sso-proxy}
DIR=${RELEASE_NOTES_DIR:-docs/releases}

check() {
  local version=$1 file="$DIR/$1.md" errors=0
  if [[ ! "$version" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "::error::Versione non valida: $version (atteso vX.Y.Z)"
    return 1
  fi
  if [[ ! -f "$file" ]]; then
    echo "::error file=$file::Note di rilascio mancanti: crea $file (modello in $DIR/README.md)"
    return 1
  fi
  # Righe intere, CR finale tollerato (file salvati con CRLF). Niente pipe in
  # grep -q: con pipefail l'uscita anticipata di grep fa fallire tr (SIGPIPE).
  local text
  text=$(tr -d '\r' < "$file")
  for heading in '## Changelog' '### Sicurezza'; do
    if ! grep -qx -- "$heading" <<< "$text"; then
      echo "::error file=$file::Manca il titolo «$heading»"
      errors=1
    fi
  done
  # Sezione Sicurezza mai vuota: le modifiche, o una riga che dice che non ce ne sono.
  if [[ $errors -eq 0 ]] && ! awk '/^### Sicurezza$/{s=1; next} /^#/{s=0} s && NF {found=1} END{exit !found}' <<< "$text"; then
    echo "::error file=$file::«### Sicurezza» vuota: elencare le modifiche o scrivere «Nessuna modifica di sicurezza.»"
    errors=1
  fi
  [[ $errors -eq 0 ]] && echo "Note di rilascio $version: ok ($file)"
  return $errors
}

# Note + digest pubblicati (<dir>/<immagine>, gli artifact digest-* di release.yml).
body() {
  local version=$1 dir=$2 img digest
  check "$version" >&2
  for img in "${IMAGES[@]}"; do
    [[ -s "$dir/$img" ]] || { echo "::error::digest di $img mancante in $dir" >&2; return 1; }
  done
  tr -d '\r' < "$DIR/$version.md"
  printf '\n## Immagini\n\n'
  for img in "${IMAGES[@]}"; do
    digest=$(tr -d '\r\n' < "$dir/$img")
    printf -- '- `%s-%s:%s@%s`\n' "$IMAGE_BASE" "$img" "${version#v}" "$digest"
  done
  printf '\nFirmate con cosign (keyless), con attestazioni provenance SLSA e SBOM CycloneDX. In produzione `VERIFY_IMAGES=true` (default) le verifica prima di avviare lo stack; a mano: `gh attestation verify oci://<immagine>@<digest> -R Provincia-di-Pescara/pa-sso-proxy`.\n'
}

case "${1:-}" in
  check)
    check "${2:?versione mancante}"
    ;;
  body)
    body "${2:?versione mancante}" "${3:?cartella dei digest mancante}"
    ;;
  check-publiccode)
    version=$(tr -d '\r' < publiccode.yml | sed -n 's/^softwareVersion: *"\{0,1\}\([^"]*\)"\{0,1\} *$/\1/p')
    check "v${version#v}"
    ;;
  *)
    echo "Uso: $0 check vX.Y.Z | check-publiccode | body vX.Y.Z <dir>" >&2
    exit 2
    ;;
esac
