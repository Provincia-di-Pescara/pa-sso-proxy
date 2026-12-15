#!/usr/bin/env bash
# e2e IT-Wallet col wallet-conformance-test di PagoPA (NON in CI, vedi README.md).
#
# Avvia lo stack (progetto compose "wct") con il fronte TLS e il trust anchor di
# test, configura il wallet da WebUI, lancia `wct test:presentation --tests happy`.
# Lascia lo stack su: `docker compose -p wct ... down -v` per spegnerlo.
#
# Variabili: SATOSA_IMAGE, CONFIG_API_IMAGE, NGINX_IMAGE (default: immagini locali
# di `docker compose build`), WCT_IMAGE (default wct-local, vedi README),
# WCT_PORT (porta host di nginx, default 18090), WCT_VERSION (V1_4).
set -euo pipefail

# Git Bash: path Windows (C:/...) e niente conversione dei path solo per docker
# (curl la vuole per -o /dev/null).
abs() { (cd "$1" && (pwd -W 2>/dev/null || pwd)); }
docker() { MSYS_NO_PATHCONV=1 command docker "$@"; }
here="$(abs "$(dirname "$0")")"
repo="$(abs "$(dirname "$0")/../../..")"
port="${WCT_PORT:-18090}"
env_file="$here/.env.wct"
wct_image="${WCT_IMAGE:-wct-local}"
base="http://127.0.0.1:$port"
jar="$here/.cookies.wct"
trap 'rm -f "$jar"' EXIT

if [ ! -f "$env_file" ]; then
  rand() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
  cat > "$env_file" <<EOF
PROXY_HOSTNAME=localhost
PROXY_HOST_PORT=127.0.0.1:$port
ADMIN_USER=admin
ADMIN_PASSWORD=$(rand)
ADMIN_2FA_ENABLED=false
SESSION_HTTPS_ONLY=false
SESSION_SECRET=$(rand)
POSTGRES_PASSWORD=$(rand)
SATOSA_HASH_SALT=$(rand)
SATOSA_STATE_ENCRYPTION_KEY=$(rand)
CF_HASH_KEY=$(rand)
SATOSA_IMAGE=${SATOSA_IMAGE:-pa-sso-proxy-satosa}
CONFIG_API_IMAGE=${CONFIG_API_IMAGE:-pa-sso-proxy-config-api}
NGINX_IMAGE=${NGINX_IMAGE:-pa-sso-proxy-nginx}
VERIFY_IMAGES=false
ITW_DIR=$here
EOF
fi
compose() { docker compose -p wct --env-file "$env_file" -f "$repo/docker-compose.yaml" -f "$here/docker-compose.override.yaml" "$@"; }

compose up -d
for _ in $(seq 1 60); do curl -fsS "$base/health" >/dev/null 2>&1 && break; sleep 3; done

pw="$(sed -n 's/^ADMIN_PASSWORD=//p' "$env_file")"
c() { curl -s -o /dev/null -w '%{http_code}\n' -b "$jar" -c "$jar" "$@"; }
c --data-urlencode username=admin --data-urlencode "password=$pw" "$base/admin/login"
c --data-urlencode "org_name=Ente e2e" --data-urlencode "org_display_name=Ente e2e" \
  --data-urlencode "org_url=https://ente.example.invalid" --data-urlencode proxy_hostname=localhost \
  --data-urlencode ipa_code=c_e2e --data-urlencode org_city=Pescara \
  --data-urlencode contact_email=e2e@example.invalid "$base/admin/settings"
c -X POST "$base/admin/certs/generate"
c -X POST "$base/admin/itwallet/keys/generate"
# trust_anchor_url = TA del tool (issuer della PID); authority_hint = TA di test
# che registra il verifier. trust_anchor_jwks vuoto: chiavi lette dalla EC del TA.
c --data-urlencode environment=personalizzato \
  --data-urlencode trust_anchor_url=https://trust-anchor.wct.example.org:3001 \
  --data-urlencode authority_hint_url=https://rp-ta.e2e.example.org \
  --data-urlencode "organization_name=Ente e2e" --data-urlencode "client_name=Ente e2e" \
  --data-urlencode contact_email=e2e@example.invalid \
  --data-urlencode logo_uri=https://localhost/static/itwallet/it-wallet-mark.svg \
  "$base/admin/itwallet/settings"
c --data-urlencode enabled=yes --data-urlencode confirmed=yes "$base/admin/itwallet/toggle"

sleep 5
satosa="$(compose ps -q satosa)"
docker exec -i -u 10001 "$satosa" /.venv/bin/python - < "$here/patch_dcql.py"
docker restart "$satosa" >/dev/null
for _ in $(seq 1 40); do
  [ "$(docker inspect -f '{{.State.Health.Status}}' "$satosa")" = healthy ] && break; sleep 4
done

front="$(compose ps -q tls-front)"
docker run --rm --network "container:$front" \
  -v wct_wct_data:/wallet-conformance-test/data \
  -v wct_e2e_tls:/tls:ro -v "$here:/itw:ro" \
  -e NODE_EXTRA_CA_CERTS=/tls/ca.pem -e OIDF_SERVERS_BIND_ADDRESS=0.0.0.0 \
  "$wct_image" test:presentation --file-ini /itw/config.ini --tests happy \
  --wallet-version "${WCT_VERSION:-V1_4}"
