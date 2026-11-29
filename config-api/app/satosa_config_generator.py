import asyncio
import base64
import json
import logging
import os
import random
import ssl
import urllib.parse
import urllib.request
from typing import Optional

logger = logging.getLogger(__name__)

import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import itwallet_backend_config as itwallet_cfg
from app.models import CieConfig, EnteSettings, ItWalletConfig, JwkKey, OIDCClient, SpidIdP
from app.saml_metadata import MAX_METADATA_BYTES, InvalidMetadata, check_idp_metadata
from app.spid_seeder import EIDAS_ENTITY_IDS, FICEP_ENTITY_IDS
from app.url_validation import valid_public_url
from app.version import get_display_version

SATOSA_CONF_DIR = os.environ.get("SATOSA_CONF_DIR", "/satosa-conf")
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")

_TEST_ALIASES = {"spid-demo", "spid-validator"}
_EIDAS_ALIASES = {"eidas-qa", "eidas-prod"}
_EIDAS_ENTITY_IDS = EIDAS_ENTITY_IDS


def _base_url(hostname: str) -> str:
    """Return the public base URL for SATOSA. PROXY_BASE_URL overrides hostname."""
    return os.environ.get("PROXY_BASE_URL", "").rstrip("/") or f"https://{hostname}"


def _cie_oidc_client_id(hostname: str) -> str:
    return f"{_base_url(hostname)}/CieOidcRp"


def _decode_jwt_payload(token: str) -> dict:
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    padded = parts[1] + "==" * (-len(parts[1]) % 4)
    try:
        return json.loads(base64.urlsafe_b64decode(padded))
    except Exception:
        return {}


def _trust_mark_id_from_jwt(trust_mark_jwt: str) -> str:
    """Extract 'id' claim from trust mark JWT payload."""
    return _decode_jwt_payload(trust_mark_jwt).get("id", "")


_SPID_BACKEND_CLASS = "backends.spidsaml2.SpidSAMLBackend"
_OIDC_FRONTEND_CLASS = "satosa.frontends.openid_connect.OpenIDConnectFrontend"
_OIDC_FRONTEND_EXT_CLASS = "oidc_frontend_ext.OIDCFrontendWithEndSession"

# Custom OIDC frontend extension deployed to satosa-conf:
# - scope e parametro `claims` limitati agli `allowed_scopes` del client
#   (SATOSA/pyop non li applicano: senza questo filtro ogni client otteneva
#   tutti i dati del cittadino chiedendoli); quello che viene tolto è segnalato
#   a config-api (/internal/scope-rejected) per l'avviso in dashboard
# - end_session_endpoint nel discovery + RP-initiated logout, con redirect
#   solo verso l'origine di una redirect_uri registrata (prima: open redirect)
# - richiesta di login già completata (es. riaperta dalla cronologia): pagina
#   d'errore del proxy subito, invece di rifare SPID/CIE e fallire sul client
_OIDC_FRONTEND_EXT_PY = '''\
import hashlib
import json
import logging
import os
import threading
import urllib.request
from urllib.parse import urlsplit

from oic.oic import scope2claims
from satosa.frontends.openid_connect import OpenIDConnectFrontend
from satosa.response import SeeOther, Response

logger = logging.getLogger(__name__)

CLAIMS_TARGETS = ("userinfo", "id_token")
REPORT_URL = os.environ.get("CONFIG_API_INTERNAL_URL", "http://config-api:8000").rstrip("/") + "/internal/scope-rejected"


def _post_report(payload):
    try:
        req = urllib.request.Request(
            REPORT_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=2).close()
    except Exception:
        pass


def report_dropped(client_id, scopes, claims):
    """Avvisa config-api (dashboard) senza rallentare il login: thread a parte,
    errori ignorati."""
    payload = {"client_id": client_id, "scopes": list(scopes), "claims": list(claims)}
    threading.Thread(target=_post_report, args=(payload,), daemon=True).start()


def _single(value):
    if isinstance(value, list):
        return value[0] if value else None
    return value


def filter_authn_request(request, client, extra_scopes, to_claims=scope2claims):
    """Toglie da `request` (dict, modificato sul posto) scope e claim non
    consentiti al client. Restituisce (scope_tolti, claim_tolti).

    Client senza `allowed_scopes` (config precedente): nessun filtro.
    `openid` resta sempre consentito (senza, pyop rifiuta la richiesta)."""
    if not client or client.get("allowed_scopes") is None:
        return [], []
    allowed = set(client["allowed_scopes"]) | {"openid"}
    dropped_scopes, dropped_claims = [], []

    scope = _single(request.get("scope"))
    if scope is not None:
        requested = scope.split()
        kept = [s for s in requested if s in allowed]
        dropped_scopes = [s for s in requested if s not in allowed]
        request["scope"] = " ".join(kept)

    claims_raw = _single(request.get("claims"))
    if claims_raw is not None:
        allowed_claims = set(to_claims(sorted(allowed), extra_scope_dict=extra_scopes))
        try:
            claims = json.loads(claims_raw)
        except ValueError:
            claims = None
        if not isinstance(claims, dict):
            request.pop("claims", None)
            dropped_claims = ["<claims non valido>"]
        else:
            filtered = {}
            for target in CLAIMS_TARGETS:
                wanted = claims.get(target)
                if not isinstance(wanted, dict):
                    continue
                keep = {k: v for k, v in wanted.items() if k in allowed_claims}
                dropped_claims += [k for k in wanted if k not in allowed_claims]
                if keep:
                    filtered[target] = keep
            if filtered:
                request["claims"] = json.dumps(filtered)
            else:
                request.pop("claims", None)
    return dropped_scopes, dropped_claims


def _origin(uri):
    try:
        parts = urlsplit(uri)
    except ValueError:
        return None
    if parts.scheme not in ("https", "http") or not parts.hostname:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    return (parts.scheme, parts.hostname.lower(), port)


# Richieste di login già portate a termine (codice consegnato al client).
DONE_PREFIX = "oidc:done:"
DONE_TTL = 7 * 24 * 3600
# Client interni: "torna all'applicativo" = pagina di partenza, non la radice
START_PAGES = {"__spid_verifica__": "/verifica", "__admin_test__": "/admin/test-client"}


def request_fingerprint(request):
    """Impronta di una richiesta di autorizzazione, o None se non è
    riconoscibile: servono state e almeno uno tra code_challenge e nonce
    (casuali a ogni tentativo). Un client con state fisso e senza PKCE/nonce
    produrrebbe la stessa impronta a ogni login legittimo."""
    def get(key):
        return _single(request.get(key)) or ""
    if not get("state") or not (get("code_challenge") or get("nonce")):
        return None
    parts = [get(k) for k in ("client_id", "state", "redirect_uri", "code_challenge", "nonce")]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def back_to_app_url(client_id, redirect_uri, clients):
    """Pagina a cui rimandare l'utente: solo se redirect_uri è registrata per
    il client (mai un redirect verso un indirizzo arbitrario)."""
    client = clients.get(client_id) if client_id else None
    if not client or redirect_uri not in (client.get("redirect_uris") or []):
        return None
    origin = _origin(redirect_uri)
    if origin is None:
        return None
    scheme, host, port = origin
    default = 443 if scheme == "https" else 80
    base = "{}://{}{}".format(scheme, host, "" if port == default else ":{}".format(port))
    return base + START_PAGES.get(client_id, "/")


def logout_redirect_allowed(uri, clients):
    """True se `uri` ha la stessa origine di una redirect_uri registrata."""
    target = _origin(uri)
    if target is None:
        return False
    for client in clients.values():
        for registered in client.get("redirect_uris") or []:
            if _origin(registered) == target:
                return True
    return False


class OIDCFrontendWithEndSession(OpenIDConnectFrontend):
    def register_endpoints(self, backend_names):
        url_map = super().register_endpoints(backend_names)
        end_session_url = "{}/end_session".format(self.endpoint_baseurl)
        self.provider.configuration_information["end_session_endpoint"] = end_session_url
        url_map.append(("^{}/end_session$".format(self.name), self.end_session))
        return url_map

    def _done_store(self):
        """Redis del frontend (DB 1); None se non configurato o non disponibile."""
        if getattr(self, "_done", None) is None:
            db_uri = (getattr(self, "config", None) or {}).get("db_uri")
            if not db_uri:
                return None
            try:
                import redis
                self._done = redis.Redis.from_url(db_uri)
            except Exception as exc:
                logger.warning("Registro richieste completate non disponibile: %s", exc)
                return None
        return self._done

    def _already_completed(self, request):
        fp = request_fingerprint(request)
        store = self._done_store() if fp else None
        if store is None:
            return False
        try:
            return bool(store.exists(DONE_PREFIX + fp))
        except Exception as exc:
            # solo esperienza utente: senza Redis decide il client (state, code monouso)
            logger.warning("Controllo richiesta già completata saltato: %s", exc)
            return False

    def _mark_completed(self, request):
        fp = request_fingerprint(request)
        store = self._done_store() if fp else None
        if store is None:
            return
        try:
            store.set(DONE_PREFIX + fp, b"1", nx=True, ex=DONE_TTL)
        except Exception as exc:
            logger.warning("Richiesta completata non registrata: %s", exc)

    def handle_authn_response(self, context, internal_resp):
        try:
            auth_req = self._get_authn_request_from_state(context.state)
            original = auth_req.to_dict() if hasattr(auth_req, "to_dict") else dict(auth_req)
        except Exception:
            original = None
        response = super().handle_authn_response(context, internal_resp)
        if original:
            self._mark_completed(original)
        return response

    def handle_authn_request(self, context):
        request = context.request
        if isinstance(request, dict) and self._already_completed(request):
            from backends.proxy_errors import render_proxy_error
            client_id = _single(request.get("client_id"))
            logger.warning(
                "Client %s: richiesta di login già completata (riaperta dalla cronologia?)",
                client_id,
            )
            return render_proxy_error(
                context,
                {"message_key": "error.oidc.request_reused",
                 "troubleshoot_key": "error.oidc.request_reused.troubleshoot"},
                status="400 Bad Request",
                cancel_url=back_to_app_url(
                    client_id, _single(request.get("redirect_uri")), self.provider.clients
                ),
                cancel_label_key="error.button.back_to_app",
                hide_retry=True,
            )
        if isinstance(request, dict):
            client_id = _single(request.get("client_id"))
            client = self.provider.clients.get(client_id) if client_id else None
            dropped_scopes, dropped_claims = filter_authn_request(
                request, client, self.config["provider"].get("extra_scopes")
            )
            if dropped_scopes or dropped_claims:
                logger.warning(
                    "Client %s: scope/claim non consentiti rimossi (scope=%s, claims=%s)",
                    client_id, dropped_scopes, dropped_claims,
                )
                report_dropped(client_id, dropped_scopes, dropped_claims)
        return super().handle_authn_request(context)

    def end_session(self, context):
        params = context.request or {}
        redirect_uri = _single(params.get("post_logout_redirect_uri"))
        if redirect_uri:
            if logout_redirect_allowed(redirect_uri, self.provider.clients):
                return SeeOther(redirect_uri)
            logger.warning("end_session: post_logout_redirect_uri non registrata: %r", redirect_uri[:200])
        return Response("Logout completato", status="200 OK")
'''


_SATOSA_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def _satosa_logging() -> dict:
    # Senza LOGGING il fork SATOSA applica un default DEBUG hardcoded
    # (proxy_server.make_app): a quel livello il backend CIE stampa la propria
    # config completa, chiavi private JWK incluse. DEBUG solo su richiesta esplicita.
    level = os.environ.get("SATOSA_LOG_LEVEL", "INFO").strip().upper()
    if level not in _SATOSA_LOG_LEVELS:
        logger.warning("SATOSA_LOG_LEVEL=%r non valido, uso INFO", level)
        level = "INFO"
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "simple": {
                "format": "[%(asctime)s] [%(levelname)s] [%(name)s.%(funcName)s] %(message)s"
            }
        },
        "handlers": {
            "stdout": {
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stdout",
                "level": level,
                "formatter": "simple",
            }
        },
        # pyeudiw (backend IT-Wallet) a DEBUG logga request/response del wallet:
        # stesso livello di satosa, mai DEBUG se non richiesto.
        "loggers": {"satosa": {"level": level}, "pyeudiw": {"level": level}},
        "root": {"level": level, "handlers": ["stdout"]},
    }


def _proxy_yaml(hostname: str, include_cie_oidc: bool, include_itwallet: bool = False) -> dict:
    backend_modules = [
        "/satosa-conf/spid_backend.yaml",
    ]
    if include_cie_oidc:
        backend_modules.append("/satosa-conf/cie_oidc_backend.yaml")
    if include_itwallet:
        backend_modules.append(f"/satosa-conf/{itwallet_cfg.BACKEND_FILENAME}")
    return {
        "BASE": _base_url(hostname),
        "INTERNAL_ATTRIBUTES": "/satosa_proxy/internal_attributes.yaml",
        "COOKIE_STATE_NAME": "satosa_state",
        "STATE_ENCRYPTION_KEY": os.environ.get("SATOSA_STATE_ENCRYPTION_KEY", "changeme-generate-random-state-key-32chars"),
        "USER_ID_HASH_SALT": os.environ.get("SATOSA_HASH_SALT", "changeme"),
        "CONSENT": {"enable": False},
        "BACKEND_MODULES": backend_modules,
        "FRONTEND_MODULES": ["/satosa-conf/oidc_frontend.yaml"],
        "CUSTOM_PLUGIN_MODULE_PATHS": ["/satosa-conf"],
        "MICRO_SERVICES": [
            "/satosa-conf/disco_to_target_issuer.yaml",
            "/satosa-conf/default_router.yaml",
            "/satosa-conf/access_log_reporter.yaml",
        ],
        "LOGGING": _satosa_logging(),
    }


def _redis_db_url(db: int) -> str:
    """REDIS_URL con il numero di database sostituito (stesso host/credenziali)."""
    redis_url = os.environ.get("REDIS_URL", REDIS_URL)
    scheme, hostpath = redis_url.split("://", 1)
    return f"{scheme}://{hostpath.split('/')[0]}/{db}"


def _oidc_frontend_yaml(hostname: str) -> dict:
    base = _base_url(hostname)
    # Use Redis DB 1 for OIDC authz_state — CIE backend occupies DB 0
    redis_db1 = _redis_db_url(1)
    return {
        "name": "OIDC",
        "module": _OIDC_FRONTEND_EXT_CLASS,
        "issuer": base,
        "config": {
            "signing_key_path": "/satosa-conf/oidc_signing_key.pem",
            "client_db_path": "/satosa-conf/oidc_clients.json",
            "db_uri": redis_db1,
            "provider": {
                "response_types_supported": ["code"],
                "scopes_supported": ["openid", "profile", "email", "legal_entity"],
                "subject_types_supported": ["pairwise", "public"],
                "id_token_lifetime": 3600,
                # extra_scopes replaces (not extends) the default oic scope→claims mapping,
                # so profile must include all standard OIDC profile claims + fiscal_number
                "extra_scopes": {
                    "profile": [
                        "name", "given_name", "family_name", "middle_name", "nickname",
                        "profile", "picture", "website", "gender", "birthdate",
                        "zoneinfo", "locale", "updated_at", "preferred_username",
                        "fiscal_number",
                    ],
                    # Claim azienda rilasciati solo ai client che richiedono
                    # esplicitamente lo scope legal_entity (minimizzazione dati).
                    # Presenti solo per identita' SPID persona giuridica (fiscal_number
                    # con prefisso PG:IT-<piva>) - l'IdP non li invia per persona
                    # fisica, l'applicativo verifica la loro presenza.
                    "legal_entity": ["company_name", "registered_office", "iva_code"],
                },
            },
        },
    }


# Directory where entrypoint.sh pre-downloads remote metadata files so that
# pysaml2 never makes outbound HTTP calls at startup (avoids SourceNotFound crash).
_REMOTE_META_DIR = "/satosa-conf/remote-metadata"
_EMPTY_META = '<?xml version="1.0"?><EntitiesDescriptor xmlns="urn:oasis:names:tc:SAML:2.0:metadata"/>'


def _download_metadata(url: str) -> bytes:
    # urllib apre anche file:// e ftp://: solo http(s).
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        raise ValueError(f"schema URL non ammesso: {url[:80]}")
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "config-api/1.0"})
    with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
        return resp.read(MAX_METADATA_BYTES + 1)


def _write_atomic(path: str, data: bytes) -> None:
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _metadata_ok(content: str, alias: str) -> bool:
    try:
        check_idp_metadata(content)
        return True
    except InvalidMetadata as exc:
        logger.warning("metadata_cache di %s non valido, ignorato: %s", alias, exc)
        return False


async def _ensure_remote_metadata(conf_dir: str, idps: list) -> None:
    """Allinea remote-metadata/<alias>.xml (letti da pysaml2) per IdP di test/eIDAS.

    Fonte, in ordine:
    1. metadata_cache in DB (aggiornato da refresh manuale e cron notturno):
       il file viene riscritto se diverso, così un refresh arriva davvero a SATOSA;
    2. senza cache valida: download da metadata_url se il file manca o se l'URL
       è cambiato rispetto all'ultimo download (<alias>.xml.url);
    3. download fallito: file esistente tenuto (stale-but-valid), altrimenti
       placeholder vuoto, così SATOSA ricarica senza FileNotFoundError.
    Prima il file veniva scritto solo se mancante: né refresh né cambio di URL
    arrivavano mai a SATOSA.
    """
    remote_meta_dir = os.path.join(conf_dir, "remote-metadata")
    os.makedirs(remote_meta_dir, exist_ok=True)

    for idp in idps:
        alias, url = idp.alias, idp.metadata_url
        dest = os.path.join(remote_meta_dir, f"{_meta_slug(alias)}.xml")
        marker = dest + ".url"

        cache = getattr(idp, "metadata_cache", None) or ""
        if cache and _metadata_ok(cache, alias):
            data = cache.encode("utf-8")
            current = open(dest, "rb").read() if os.path.exists(dest) else None
            if current != data:
                _write_atomic(dest, data)
                logger.info("remote metadata written from DB cache: %s", alias)
            _write_atomic(marker, url.encode("utf-8"))
            continue

        last_url = open(marker, encoding="utf-8").read() if os.path.exists(marker) else None
        if os.path.exists(dest) and last_url == url:
            continue

        try:
            data = await asyncio.to_thread(_download_metadata, url)
            check_idp_metadata(data)
            _write_atomic(dest, data)
            _write_atomic(marker, url.encode("utf-8"))
            logger.info("remote metadata downloaded: %s <- %s", alias, url)
        except Exception as e:
            logger.warning("remote metadata fetch failed for %s (%s): %s", alias, url, e)
            if not os.path.exists(dest):
                _write_atomic(dest, _EMPTY_META.encode("utf-8"))
                logger.warning("wrote empty metadata placeholder for %s", alias)


def _meta_slug(alias: str) -> str:
    """Return a filesystem-safe filename (without extension) for an IdP alias."""
    return alias.replace("/", "_").replace(" ", "_")


def _spid_backend_yaml(
    hostname: str,
    enabled_idps: list,
    cert_path: str,
    key_path: str,
    settings: "EnteSettings",
    test_idp_client_ids: list[str] | None = None,
) -> dict:
    local_metadata = ["/satosa-conf/spid-entities-idps.xml"]
    # Production IdPs are already in the local aggregate XML.
    # Demo/test and eIDAS IdPs are pre-downloaded by entrypoint.sh into
    # _REMOTE_META_DIR so pysaml2 reads local files — never blocks on network.
    extra_local = [
        f"{_REMOTE_META_DIR}/{_meta_slug(idp.alias)}.xml"
        for idp in enabled_idps
        if idp.metadata_url and idp.alias in (_TEST_ALIASES | _EIDAS_ALIASES)
    ]
    metadata_config = {"local": local_metadata + extra_local}

    sp_config = {
        "key_file": key_path,
        "cert_file": cert_path,
        "encryption_keypairs": [{"key_file": key_path, "cert_file": cert_path}],
        "attribute_map_dir": "/satosa_proxy/attributes-map",
        "custom_attribute_consuming_services": [
            {
                "service_name": "min",
                "attributes": ["spidCode", "name", "familyName", "fiscalNumber", "email"],
            },
            {
                "service_name": "med",
                "attributes": ["spidCode", "name", "familyName", "fiscalNumber", "email", "gender", "dateOfBirth", "placeOfBirth", "countyOfBirth", "mobilePhone"],
            },
            {
                "service_name": "max",
                "attributes": [
                    "spidCode", "name", "familyName", "placeOfBirth", "countyOfBirth",
                    "dateOfBirth", "gender", "companyName", "registeredOffice",
                    "fiscalNumber", "ivaCode", "idCard", "mobilePhone", "email",
                    "domicileStreetAddress", "domicilePostalCode", "domicileMunicipality",
                    "domicileProvince", "domicileNation", "expirationDate", "digitalAddress"
                ],
            }
        ],
        "organization": {
            "display_name": [[settings.org_display_name, "it"]],
            "name": [[settings.org_name, "it"]],
            "url": [[settings.org_url, "it"]],
        },
        "contact_person": [
            {
                "contact_type": "other",
                "email_address": settings.contact_email,
                "telephone_number": settings.contact_phone,
                "FiscalCode": settings.vat_number,
                "IPACode": settings.ipa_code,
                "Public": "",
            }
        ],
        "metadata": metadata_config,
        # IdP di test (demo, validator): spidsaml2 li accetta solo dal client
        # __spid_verifica__ (pagina /verifica), riconoscendoli dal file di origine.
        "test_idp_metadata_files": [
            f"{_REMOTE_META_DIR}/{_meta_slug(idp.alias)}.xml"
            for idp in enabled_idps
            if idp.metadata_url and idp.alias in _TEST_ALIASES
        ],
        # Client OIDC degli applicativi autorizzati agli IdP di test (flag per
        # client, collaudo); /verifica (__spid_verifica__) è sempre ammesso.
        "test_idp_client_ids": sorted(test_idp_client_ids or []),
        # Tutti gli entity ID FICEP: spidsaml2 rifiuta quelli diversi da
        # ficep_entity_id o con eIDAS spento (es. tile FICEP del registro SPID).
        "ficep_entity_ids": sorted(FICEP_ENTITY_IDS),
        "ficep_enable": getattr(settings, "eidas_enabled", False) is True,
        "legal_entity_enable": getattr(settings, "legal_entity_enabled", False) is True,
        # ficep_entity_id: entity ID of the FICEP SP-proxy. Used by spidsaml2 backend
        # to set attribute_consuming_service_index=99 in the AuthnRequest when the
        # selected IdP is the eIDAS FICEP node (instead of the default SPID index 0).
        # ficep_default_acs_index must match the ACS index declared in the SP metadata.
        **({"ficep_entity_id": _EIDAS_ENTITY_IDS[eidas_idp.alias],
            "ficep_default_acs_index": 99}
           if (eidas_idp := next(
               (idp for idp in enabled_idps if idp.alias in _EIDAS_ALIASES), None))
           else {}),
        "entityid": "<base_url>/<name>/metadata",
        "accepted_time_diff": 10,
        "service": {
            "sp": {
                "authn_requests_signed": True,
                "want_response_signed": True,
                "want_assertions_signed": True,
                "signing_algorithm": "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256",
                "digest_algorithm": "http://www.w3.org/2001/04/xmlenc#sha256",
                "only_use_keys_in_metadata": True,
                "name_id_format_allow_create": False,
                "name_id_format": "urn:oasis:names:tc:SAML:2.0:nameid-format:transient",
                "requested_attribute_name_format": "urn:oasis:names:tc:SAML:2.0:attrname-format:basic",
                "allow_unknown_attributes": True,
                "allow_unsolicited": True,
                "required_attributes": ["spidCode", "name", "familyName", "fiscalNumber", "email"],
                "endpoints": {
                    "assertion_consumer_service": [
                        ["<base_url>/<name>/acs/post", "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"],
                    ],
                    "single_logout_service": [
                        ["<base_url>/<name>/ls/post/", "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"],
                    ],
                    "discovery_response": [
                        ["<base_url>/<name>/disco", "urn:oasis:names:tc:SAML:profiles:SSO:idp-discovery-protocol"],
                    ],
                },
            }
        },
    }
    return {
        "name": "spidSaml2",
        "module": _SPID_BACKEND_CLASS,
        "metadata": metadata_config,
        "config": {
            # Registro anti-replay delle assertion (spidsaml2.mark_assertions_used),
            # Redis DB 2: 0 = backend CIE, 1 = authz state del frontend OIDC.
            "replay_cache_url": _redis_db_url(2),
            "template_folder": "/satosa_proxy/templates",
            "static_storage_url": f"{_base_url(hostname)}/static",
            "error_template": "spid_login_error.html",
            "entityid_endpoint": True,
            "spid_allowed_acrs": [
                "https://www.spid.gov.it/SpidL1",
                "https://www.spid.gov.it/SpidL2",
                "https://www.spid.gov.it/SpidL3",
            ],
            "spid_acr_comparison": "minimum",
            "acr_mapping": {"": "https://www.spid.gov.it/SpidL2"},
            "sp_config": sp_config,
            "disco_srv": f"{_base_url(hostname)}/static/disco.html",
        },
    }




def _cie_oidc_backend_yaml(
    hostname: str,
    cie_config: "CieConfig",
    settings: "EnteSettings",
    jwk_federation: dict,
    jwk_core_sig: dict,
    jwk_core_enc: dict,
    redis_url: str,
) -> dict:
    contact_email = cie_config.oidc_contact_email or settings.contact_email
    org_name = settings.org_display_name
    client_id = _cie_oidc_client_id(hostname)
    trust_mark_id = _trust_mark_id_from_jwt(cie_config.trust_mark or "") if cie_config.trust_mark else ""
    trust_marks = [{"id": trust_mark_id, "trust_mark": cie_config.trust_mark}] if trust_mark_id else []

    db_config = {
        "redis": {
            "module": "backends.cieoidc.storage.impl.redis_storage",
            "class": "RedisStorage",
            "init_params": {"url": redis_url, "ttl": 7200},
        }
    }
    httpc_params = {"connection": {"ssl": True}, "session": {"timeout": 6}}
    metadata = {
        "federation_entity": {
            "federation_resolve_endpoint": f"{_base_url(hostname)}/CieOidcRp/resolve",
            "organization_name": org_name,
            "homepage_uri": cie_config.homepage_uri,
            "policy_uri": cie_config.policy_uri,
            "logo_uri": cie_config.logo_uri,
            "contacts": [contact_email],
        },
        "openid_relying_party": {
            "application_type": "web",
            "client_id": client_id,
            "client_name": org_name,
            "organization_name": org_name,
            "client_registration_types": ["automatic"],
            "signed_jwks_uri": f"{_base_url(hostname)}/CieOidcRp/openid_relying_party/jwks.jose",
            "jwks": None,
            "contacts": [contact_email],
            "grant_types": ["refresh_token", "authorization_code"],
            "redirect_uris": [f"{_base_url(hostname)}/CieOidcRp/oidc/callback"],
            "response_types": ["code"],
            "subject_type": "pairwise",
            "id_token_signed_response_alg": "RS256",
            "userinfo_signed_response_alg": "RS256",
            "userinfo_encrypted_response_alg": "RSA-OAEP",
            "userinfo_encrypted_response_enc": "A256CBC-HS512",
            "token_endpoint_auth_method": "private_key_jwt",
            "scope": "openid profile email",
            "code_challenge": {"length": 64, "method": "S256"},
            "claim": {
                "id_token": {
                    "sub": {"essential": True},
                    "family_name": {"essential": True},
                    "given_name": {"essential": True},
                },
                "userinfo": {
                    "sub": None,
                    "given_name": {"essential": True},
                    "family_name": {"essential": True},
                    "email": {"essential": True},
                    "https://attributes.eid.gov.it/fiscal_number": {"essential": True},
                },
            },
        },
    }

    endpoint_base = {
        "metadata": metadata,
        "jwks_federation": [jwk_federation],
        "jwks_core": [jwk_core_sig, jwk_core_enc],
        "entity_type": "openid_relying_party",
        "entity_configuration_exp": 525600,
        "default_sig_alg": "RS256",
        "authority_hints": [cie_config.authority_hint_url],
    }
    return {
        "module": "backends.cieoidc.CieOidcBackend",
        "name": "CieOidcRp",
        "config": {
            "network": {"httpc_params": httpc_params},
            "storage": db_config,
            "providers": [cie_config.oidc_provider_url],
            "security_operations": {
                "hash": {"default": {"func": "SHA-256"}},
                "sign": {
                    "default": {"alg": "RS256"},
                    "supported": {"alg": ["RS256", "RS384", "RS512", "ES256", "ES384", "ES512"]},
                },
                "encrypt": {
                    "default": {"alg": "RSA-OAEP", "enc": "A256CBC-HS512"},
                    "supported": {
                        "alg": [
                            "RSA-OAEP", "RSA-OAEP-256", "ECDH-ES",
                            "ECDH-ES+A128KW", "ECDH-ES+A192KW", "ECDH-ES+A256KW",
                        ],
                        "enc": [
                            "A128CBC-HS256", "A192CBC-HS384", "A256CBC-HS512",
                            "A128GCM", "A192GCM", "A256GCM",
                        ],
                    },
                },
            },
            "jwks": {
                "federation": [jwk_federation],
                "core": [jwk_core_sig, jwk_core_enc],
            },
            "metadata": metadata,
            "trust_chain": {
                "config": {
                    "cache_ttl": 0,
                    "trust_anchor": [cie_config.trust_anchor_url],
                    "httpc_params": httpc_params,
                }
            },
            "endpoints": {
                "entity_config_endpoint": {
                    "module": "backends.cieoidc.endpoints.entity_configuration",
                    "class": "EntityConfigHandler",
                    "routes": [
                        "/.well-known/openid-federation",
                        "/openid_relying_party/jwks.json",
                        "/openid_relying_party/jwks.jose",
                    ],
                    "config": {**endpoint_base, "trust_marks": trust_marks},
                },
                "federation_resolve_endpoint": {
                    "module": "backends.cieoidc.endpoints.federation_resolve_endpoint",
                    "class": "FederationResolveHandler",
                    "routes": ["/resolve"],
                    "config": {**endpoint_base, "trust_marks": []},
                },
                "federation_fetch_endpoint": {
                    "module": "backends.cieoidc.endpoints.federation_fetch_endpoint",
                    "class": "FederationFetchHandler",
                    "routes": ["/fetch"],
                    "config": {**endpoint_base, "trust_marks": []},
                },
                "federation_trust_mark_status_endpoint": {
                    "module": "backends.cieoidc.endpoints.federation_trust_mark_status_endpoint",
                    "class": "FederationTrustMarkStatusHandler",
                    "routes": ["/trust_mark_status"],
                    "config": {},
                },
                "federation_list_endpoint": {
                    "module": "backends.cieoidc.endpoints.federation_list_endpoint",
                    "class": "FederationListHandler",
                    "routes": ["/list"],
                    "config": {},
                },
                "authorization_endpoint": {
                    "module": "backends.cieoidc.endpoints.authorization_endpoint",
                    "class": "AuthorizationHandler",
                    "routes": ["/oidc/authorization"],
                    "config": {
                        **endpoint_base,
                        "db_config": db_config,
                        "trust_marks": trust_marks,
                        "prompt": "consent",
                    },
                },
                "authorization_callback_endpoint": {
                    "module": "backends.cieoidc.endpoints.authorization_callback_endpoint",
                    "class": "AuthorizationCallBackHandler",
                    "routes": ["/oidc/callback"],
                    "config": {
                        **endpoint_base,
                        "db_config": db_config,
                        "httpc_params": httpc_params,
                        "trust_marks": trust_marks,
                        "default_sign_alg": "RS256",
                        "supported_sign_alg": ["RS256", "RS384", "RS512", "ES256", "ES384", "ES512"],
                        "default_enc_alg": "RSA-OAEP",
                        "default_enc_enc": "A256CBC-HS512",
                        "supported_enc_alg": [
                            "RSA-OAEP", "RSA-OAEP-256", "ECDH-ES",
                            "ECDH-ES+A128KW", "ECDH-ES+A192KW", "ECDH-ES+A256KW",
                        ],
                        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
                        "grant_type": "authorization_code",
                        "claims": {
                            "sub": ["sub"],
                            "username": [{
                                "func": "backends.cieoidc.utils.helpers.misc.issuer_prefixed_sub",
                                "kwargs": {"sep": "__"},
                            }],
                            "first_name": ["given_name", "first_name"],
                            "last_name": ["family_name", "last_name"],
                            "email": ["email", "email"],
                            "fiscal_number": [
                                "https://attributes.eid.gov.it/fiscal_number",
                                "fiscal_number",
                            ],
                        },
                    },
                },
                "extends_session_endpoint": {
                    "module": "backends.cieoidc.endpoints.extend_session_endpoint",
                    "class": "ExtendSessionHandler",
                    "routes": ["/extend_session"],
                    "config": {
                        **endpoint_base,
                        "httpc_params": httpc_params,
                        "trust_marks": trust_marks,
                        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
                        "grant_type": "refresh_token",
                    },
                },
            },
        },
    }


_EID_LANGS = ("it", "en", "fr", "de", "es")


def _eid_locale_strings(
    cie_oidc_login_url: str | None,
    settings: "EnteSettings | None" = None,
    enabled_idps: list | None = None,
    itwallet: dict | None = None,
) -> dict:
    """Dati dinamici dell'ente per la discovery, uno per lingua (contenuto identico).

    I testi sono in satosa/public/static/i18n/<lang>.json: qui solo nome ente,
    URL e login URL CIE/eIDAS/IT-Wallet, che non si traducono.
    `itwallet` (solo se il wallet è attivo): {"login_url", "test_only"}.
    """
    # Disco visibility driven by IdP enabled state (not eidas_enabled).
    # This allows temporary hiding without touching SP metadata (ficep_enable).
    eidas_idp = next(
        (idp for idp in (enabled_idps or []) if idp.alias in _EIDAS_ALIASES),
        None,
    )
    digital_id = {"cie": {"login_url": cie_oidc_login_url or ""}}
    if eidas_idp:
        eidas_entity_id = _EIDAS_ENTITY_IDS.get(eidas_idp.alias, "")
        digital_id["eidas"] = {
            "login_url": f"/spidSaml2/disco?entityID={eidas_entity_id}&return=/spidSaml2/disco"
        }
    if itwallet:
        digital_id["itwallet"] = dict(itwallet)
    _s = settings

    def _url(value):
        # Difesa anche in uscita: un valore salvato prima della validazione
        # del form (es. javascript:) non arriva alla discovery.
        value = value or ""
        return value if valid_public_url(value) else ""

    data = {
        "header": {
            "region_name": (_s.org_display_name or "") if _s else "",
            "logo_url": _url(_s.logo_url) if _s else "",
            "favicon_url": _url(_s.favicon_url) if _s else "",
        },
        "digital_id": digital_id,
        "footer": {
            "privacy_policy_url": _url(_s.privacy_url) if _s else "",
            "legal_notice_url": _url(_s.legal_notes_url) if _s else "",
            "accessibility_url": _url(_s.accessibility_url) if _s else "",
            "support_url": _url(_s.support_url) if _s else "",
        },
        "version": get_display_version(),
    }
    return {lang: data for lang in _EID_LANGS}


_ACCESS_LOG_REPORTER_PY = '''\
import json
import logging
import os
import urllib.parse
import urllib.request

from satosa.micro_services.base import ResponseMicroService

logger = logging.getLogger(__name__)

_CONFIG_API_URL = os.environ.get("CONFIG_API_INTERNAL_URL", "http://config-api:8000")


def _post_access_log(report_url, provider_type, client_id, result, error_code=None, user_type=None, idp_entity_id=None, fiscal_number_hash=None):
    try:
        payload = json.dumps({
            "provider_type": provider_type,
            "client_id": client_id,
            "result": result,
            "error_code": error_code,
            "user_type": user_type,
            "idp_entity_id": idp_entity_id,
            "fiscal_number_hash": fiscal_number_hash,
        }).encode("utf-8")
        req = urllib.request.Request(
            report_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=0.5)
    except Exception:
        pass


def _first_value(attrs, keys):
    for key in keys:
        val = attrs.get(key)
        if val:
            return val[0] if isinstance(val, list) else val
    return None


def _detect_user_type(attrs, fiscal_no):
    """PG se l identita SPID porta attributi azienda (Tipo 3/4, Purpose=PG):
    in quel caso fiscal_number resta il CF della persona fisica che opera.
    Fallback storico: fiscal number di 11 cifre = partita IVA."""
    if _first_value(attrs, ["companyName", "ivaCode", "company_name", "iva_code"]):
        return "PG"
    if not fiscal_no:
        return None
    clean_fn = str(fiscal_no).upper()
    if clean_fn.startswith("TINIT-"):
        clean_fn = clean_fn[6:]
    return "PG" if len(clean_fn) == 11 and clean_fn.isdigit() else "PF"


class AccessLogReporter(ResponseMicroService):
    def __init__(self, config, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._report_url = config.get(
            "report_url", f"{_CONFIG_API_URL}/internal/access-log"
        )

    def process(self, context, internal_data):
        client_id = None
        try:
            for v in context.state.values():
                if isinstance(v, dict) and "oidc_request" in v:
                    oidc_request = v.get("oidc_request") or ""
                    if oidc_request:
                        params = urllib.parse.parse_qs(oidc_request)
                        cid_list = params.get("client_id")
                        if cid_list:
                            client_id = cid_list[0]
                    break
        except Exception:
            pass

        user_type = None
        fiscal_no = None
        try:
            attrs = getattr(internal_data, "attributes", {}) or {}
            fiscal_no = _first_value(attrs, ["fiscal_number", "fiscalNumber", "schacpersonaluniqueid", "fiscalnumber"])
            user_type = _detect_user_type(attrs, fiscal_no)
        except Exception:
            pass

        idp_entity_id = None
        try:
            auth_info = getattr(internal_data, "auth_info", None)
            if auth_info:
                idp_entity_id = getattr(auth_info, "issuer", None) or None
        except Exception:
            pass

        provider_type = "spid"
        try:
            backend = getattr(context, "target_backend", "") or ""
            if "openid4vp" in backend.lower():
                provider_type = "itwallet"
            elif "cie" in backend.lower():
                provider_type = "cie"
            elif idp_entity_id and "eid.gov.it" in idp_entity_id.lower():
                provider_type = "eidas"
        except Exception:
            pass

        fiscal_number_hash = None
        try:
            import hmac as _hmac
            import hashlib as _hashlib
            cf_key = (os.environ.get("CF_HASH_KEY") or "default-dev-cf-hash-key").encode()
            if fiscal_no:
                normalized = str(fiscal_no).strip().upper()
                if normalized.startswith("TINIT-"):
                    normalized = normalized[6:]
                fiscal_number_hash = _hmac.new(cf_key, normalized.encode("utf-8"), _hashlib.sha256).hexdigest()
        except Exception:
            pass

        _post_access_log(self._report_url, provider_type, client_id, "success", user_type=user_type, idp_entity_id=idp_entity_id, fiscal_number_hash=fiscal_number_hash)
        return super().process(context, internal_data)
'''


_DEFAULT_BACKEND_ROUTER_PY = '''\
import logging
from satosa.context import Context
from satosa.micro_services.base import RequestMicroService

logger = logging.getLogger(__name__)


class DefaultBackendRouter(RequestMicroService):
    def __init__(self, config, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.default_backend = config.get("default_backend", "spidSaml2")
        self.cie_oidc_provider_urls = set(config.get("cie_oidc_provider_urls", []))
        # entityID fittizi -> backend (es. "wallet" -> OpenID4VP), solo se attivi
        self.entity_backends = dict(config.get("entity_backends") or {})

    def process(self, context, data):
        if not context.target_backend:
            entity_id = context.get_decoration(Context.KEY_TARGET_ENTITYID)
            if entity_id and entity_id in self.entity_backends:
                context.target_backend = self.entity_backends[entity_id]
                logger.info(f"DefaultBackendRouter: entity {entity_id} → {context.target_backend}")
            elif entity_id and self.cie_oidc_provider_urls and entity_id in self.cie_oidc_provider_urls:
                context.target_backend = "CieOidcRp"
                logger.info(f"DefaultBackendRouter: CIE OIDC entity {entity_id} → CieOidcRp")
            else:
                context.target_backend = self.default_backend
                logger.info(f"DefaultBackendRouter: set target_backend={self.default_backend}")
        return super().process(context, data)
'''


def _ensure_rsa_key(path: str) -> None:
    if os.path.exists(path):
        return
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    with open(path, "wb") as f:
        f.write(pem)


def _write(conf_dir: str, filename: str, data: dict) -> None:
    with open(os.path.join(conf_dir, filename), "w", encoding="utf-8") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True)


def _write_json(conf_dir: str, filename: str, data: dict) -> None:
    with open(os.path.join(conf_dir, filename), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


async def _load_itwallet(db: AsyncSession) -> tuple["ItWalletConfig | None", dict]:
    """Riga itwallet_config (id=1) e JWK private per ruolo ("federation", "sig", "enc")."""
    result = await db.execute(select(ItWalletConfig).where(ItWalletConfig.id == 1))
    cfg = result.scalar_one_or_none()
    keys: dict = {}
    if cfg is None:
        return None, keys
    for role, key_id in (
        ("federation", cfg.jwk_federation_id),
        ("sig", cfg.jwk_sig_id),
        ("enc", cfg.jwk_enc_id),
    ):
        if key_id:
            r = await db.execute(select(JwkKey).where(JwkKey.id == key_id))
            k = r.scalar_one_or_none()
            if k:
                keys[role] = k.private_jwk
    return cfg, keys


async def generate_satosa_config(db: AsyncSession) -> None:
    """Generate all SATOSA YAML config files from DB. No-op if proxy_hostname not set."""
    result = await db.execute(select(EnteSettings).where(EnteSettings.id == 1))
    settings = result.scalar_one_or_none()
    if not settings or not settings.proxy_hostname:
        return

    result = await db.execute(select(SpidIdP).where(SpidIdP.enabled == True))
    enabled_idps = list(result.scalars().all())

    result = await db.execute(select(CieConfig).where(CieConfig.id == 1))
    cie_config = result.scalar_one_or_none()
    cie_metadata_url = (
        cie_config.saml_metadata_url
        if cie_config
        else "https://idserver.servizicie.interno.gov.it/idp/shibboleth?Metadata"
    )

    result = await db.execute(select(JwkKey).limit(1))
    has_jwks = result.scalar_one_or_none() is not None

    jwk_federation = None
    jwk_core_sig = None
    jwk_core_enc = None
    if cie_config:
        if cie_config.jwk_federation_id:
            r = await db.execute(select(JwkKey).where(JwkKey.id == cie_config.jwk_federation_id))
            k = r.scalar_one_or_none()
            if k:
                # Strip 'use' so cryptojwt accepts the key for signing
                # (cryptojwt rejects use=federation; RFC 7517 absent=any purpose)
                jwk_federation = {kk: v for kk, v in k.private_jwk.items() if kk != "use"}
        if cie_config.jwk_core_sig_id:
            r = await db.execute(select(JwkKey).where(JwkKey.id == cie_config.jwk_core_sig_id))
            k = r.scalar_one_or_none()
            if k:
                jwk_core_sig = k.private_jwk
        if cie_config.jwk_core_enc_id:
            r = await db.execute(select(JwkKey).where(JwkKey.id == cie_config.jwk_core_enc_id))
            k = r.scalar_one_or_none()
            if k:
                jwk_core_enc = k.private_jwk

    include_cie_oidc = bool(
        cie_config is not None
        and cie_config.oidc_federation_enabled
        and cie_config.authority_hint_url
        and cie_config.trust_anchor_url
        and cie_config.oidc_provider_url
        and jwk_federation is not None
        and jwk_core_sig is not None
        and jwk_core_enc is not None
    )

    itwallet_config, itwallet_keys = await _load_itwallet(db)
    include_itwallet = False
    if itwallet_config is not None and itwallet_config.enabled:
        include_itwallet, reason = itwallet_cfg.itwallet_ready(itwallet_config, itwallet_keys)
        if not include_itwallet:
            logger.warning("IT-Wallet attivo ma configurazione incompleta (%s): backend non generato", reason)

    conf_dir = os.environ.get("SATOSA_CONF_DIR", SATOSA_CONF_DIR)
    os.makedirs(conf_dir, exist_ok=True)

    cert_path = "/satosa-conf/spid_sp_cert.pem"
    key_path = "/satosa-conf/spid_sp_key.pem"
    hostname = settings.proxy_hostname
    redis_url = os.environ.get("REDIS_URL", REDIS_URL)

    _ensure_rsa_key(os.path.join(conf_dir, "oidc_signing_key.pem"))

    with open(os.path.join(conf_dir, "default_backend_router.py"), "w", encoding="utf-8") as f:
        f.write(_DEFAULT_BACKEND_ROUTER_PY)

    with open(os.path.join(conf_dir, "oidc_frontend_ext.py"), "w", encoding="utf-8") as f:
        f.write(_OIDC_FRONTEND_EXT_PY)

    with open(os.path.join(conf_dir, "access_log_reporter.py"), "w", encoding="utf-8") as f:
        f.write(_ACCESS_LOG_REPORTER_PY)

    config_api_url = os.environ.get("CONFIG_API_INTERNAL_URL", "http://config-api:8000")
    _write(conf_dir, "access_log_reporter.yaml", {
        "name": "AccessLogReporter",
        "module": "access_log_reporter.AccessLogReporter",
        "config": {
            "report_url": f"{config_api_url}/internal/access-log",
        },
    })

    cie_oidc_urls = (
        [cie_config.oidc_provider_url]
        if include_cie_oidc and cie_config and cie_config.oidc_provider_url
        else []
    )
    _write(conf_dir, "default_router.yaml", {
        "name": "DefaultRouter",
        "module": "default_backend_router.DefaultBackendRouter",
        "config": {
            "default_backend": "spidSaml2",
            "cie_oidc_provider_urls": cie_oidc_urls,
            # /Saml2/disco?entityID=wallet -> backend OpenID4VP (solo wallet attivo)
            "entity_backends": (
                {itwallet_cfg.DISCO_ENTITY_ID: itwallet_cfg.BACKEND_NAME} if include_itwallet else {}
            ),
        },
    })

    _write(conf_dir, "disco_to_target_issuer.yaml", {
        "name": "DiscoToTargetIssuer",
        "module": "satosa.micro_services.disco.DiscoToTargetIssuer",
        "config": {"disco_endpoints": [".*/disco$"]},
    })

    result = await db.execute(select(OIDCClient).where(OIDCClient.enabled == True))
    clients = result.scalars().all()
    client_db = {}
    for c in clients:
        if not c.client_secret_plain:
            # Mai l'hash bcrypt come secret: chi lo leggesse (DB, backup, log)
            # potrebbe autenticarsi come il client. Senza secret il client è
            # escluso: va rigenerato dalla WebUI.
            logger.warning("Client OIDC %s senza secret: escluso dalla config SATOSA", c.client_id)
            continue
        client_db[c.client_id] = {
            "client_secret": c.client_secret_plain,
            "redirect_uris": list(c.redirect_uris),
            "allowed_scopes": list(c.allowed_scopes),
            "response_types": ["code"],
        }
    # Client pubblico di /verifica, sempre presente: test SPID (Demo/Validator) e,
    # in collaudo/personalizzato, IT-Wallet (ammesso dal guard test-only del wallet).
    import hmac as _hmac
    import hashlib as _hashlib
    _salt = os.environ.get("SATOSA_HASH_SALT", "changeme").encode()
    client_db["__spid_verifica__"] = {
        "client_secret": _hmac.new(_salt, b"__spid_verifica__", _hashlib.sha256).hexdigest(),
        "redirect_uris": [f"{_base_url(hostname)}/verifica/callback"],
        # legal_entity solo se l'ACS persona giuridica è nel metadata SP:
        # altrimenti il login PG dalla pagina /verifica fallirebbe sempre.
        "allowed_scopes": ["openid", "profile", "email"]
        + (["legal_entity"] if settings.legal_entity_enabled else []),
        "response_types": ["code"],
    }
    _write_json(conf_dir, "oidc_clients.json", client_db)

    # Generate and write dynamic spid-idps-default.json based on active providers
    spid_idps_json = []

    for idp in enabled_idps:
        if idp.alias == "spid-demo":
            spid_idps_json.append({
                "organization_name": "Demo Provider",
                "test": True,  # discovery: visibile solo da /verifica
                "entity_id": "https://demo.spid.gov.it",
                "logo_uri": "/static/spid/spid-agid-logo-lb.png"
            })
        elif idp.alias == "spid-validator":
            spid_idps_json.append({
                "organization_name": "AgID Validator",
                "test": True,  # discovery: visibile solo da /verifica
                "entity_id": "https://validator.spid.gov.it",
                "logo_uri": "/static/spid/spid-agid-logo-lb.png"
            })
        elif idp.alias in _EIDAS_ALIASES or idp.registry_entity_id in FICEP_ENTITY_IDS:
            # eIDAS has its own dedicated tab in the disco page — skip from SPID IdP list
            # (also the FICEP entry the AgID registry lists among the SPID IdPs).
            pass
        elif idp.registry_entity_id:
            spid_idps_json.append({
                "organization_name": idp.registry_organization_name or idp.display_name,
                "entity_id": idp.registry_entity_id,
                "logo_uri": idp.registry_logo_uri or ""
            })

    if not any(not i.get("test") for i in spid_idps_json):
        # Fallback list of production IdPs (also when only test IdPs are enabled:
        # those are hidden outside /verifica, the apps would see an empty list).
        spid_idps_json += [
            { "organization_name": "Aruba PEC", "entity_id": "https://loginspid.aruba.it", "logo_uri": "" },
            { "organization_name": "InfoCert ID", "entity_id": "https://identity.infocert.it", "logo_uri": "" },
            { "organization_name": "Poste ID", "entity_id": "https://posteid.poste.it", "logo_uri": "" },
            { "organization_name": "Sielte", "entity_id": "https://identity.sielte.it", "logo_uri": "" },
            { "organization_name": "TIM Personal ID", "entity_id": "https://login.id.tim.it/affwebservices/public/saml2sso", "logo_uri": "" },
            { "organization_name": "Lepida ID", "entity_id": "https://id.lepida.it/idp/shibboleth", "logo_uri": "" },
            { "organization_name": "Register.it", "entity_id": "https://spid.register.it", "logo_uri": "" },
            { "organization_name": "Namirial ID", "entity_id": "https://idp.namirialtsp.com/idp", "logo_uri": "" },
            { "organization_name": "TeamSystem ID", "entity_id": "https://spid.teamsystem.com/idp", "logo_uri": "" },
            { "organization_name": "Intesa Sanpaolo", "entity_id": "https://spid.intesaid.com/saml2/idp/metadata", "logo_uri": "" }
        ]
    spid_idps_json.sort(key=lambda x: x["organization_name"])


    _write_json(conf_dir, "spid-idps-default.json", spid_idps_json)

    # Generate locale overrides with correct CIE URLs (CIE is OIDC only)
    cie_oidc_login_url = (
        f"/Saml2/disco?entityID={cie_config.oidc_provider_url}"
        if include_cie_oidc and cie_config and cie_config.oidc_provider_url
        else None
    )
    test_idp_client_ids = [c.client_id for c in clients if c.allow_test_idps]
    itwallet_disco = None
    itwallet_path = os.path.join(conf_dir, itwallet_cfg.BACKEND_FILENAME)
    if include_itwallet:
        _write(conf_dir, itwallet_cfg.BACKEND_FILENAME, itwallet_cfg.build_itwallet_backend(
            itwallet_config, itwallet_keys, hostname, _redis_db_url(3), test_idp_client_ids,
        ))
        itwallet_disco = {
            "login_url": itwallet_cfg.LOGIN_URL,
            "test_only": itwallet_config.environment in itwallet_cfg.TEST_ONLY_ENVIRONMENTS,
        }

    os.makedirs(os.path.join(conf_dir, "locales"), exist_ok=True)
    for lang, strings in _eid_locale_strings(
        cie_oidc_login_url, settings, enabled_idps, itwallet=itwallet_disco,
    ).items():
        _write_json(conf_dir, f"locales/eid-{lang}.json", strings)

    _write(conf_dir, "proxy.yaml", _proxy_yaml(hostname, include_cie_oidc, include_itwallet))
    if not include_itwallet and os.path.lexists(itwallet_path):
        # Spento (o incompleto): nessuna traccia, /OpenID4VP/* risponde 404.
        # Solo DOPO proxy.yaml: un riavvio di SATOSA in mezzo troverebbe ancora
        # il backend in BACKEND_MODULES ma non il suo file.
        os.remove(itwallet_path)
    _write(conf_dir, "oidc_frontend.yaml", _oidc_frontend_yaml(hostname))
    _write(conf_dir, "spid_backend.yaml", _spid_backend_yaml(
        hostname, enabled_idps, cert_path, key_path, settings,
        test_idp_client_ids=test_idp_client_ids,
    ))

    # Write a mapping of alias -> metadata_url for every IdP whose metadata
    # is managed as a local pre-downloaded file (demo / eIDAS).  The
    # entrypoint.sh reads this file to know which URLs to curl at startup.
    remote_meta_urls = {
        idp.alias: idp.metadata_url
        for idp in enabled_idps
        if idp.metadata_url and idp.alias in (_TEST_ALIASES | _EIDAS_ALIASES)
    }
    _write_json(conf_dir, "remote-metadata-urls.json", remote_meta_urls)
    await _ensure_remote_metadata(
        conf_dir,
        [i for i in enabled_idps if i.metadata_url and i.alias in (_TEST_ALIASES | _EIDAS_ALIASES)],
    )

    if include_cie_oidc:
        _write(
            conf_dir,
            "cie_oidc_backend.yaml",
            _cie_oidc_backend_yaml(
                hostname, cie_config, settings,
                jwk_federation, jwk_core_sig, jwk_core_enc, redis_url,
            ),
        )
