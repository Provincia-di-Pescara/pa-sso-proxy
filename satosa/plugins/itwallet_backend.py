"""Backend IT-Wallet (OpenID4VP verifier): sottoclasse del backend pyeudiw.

COPY -> ``/satosa_proxy/backends/itwallet/__init__.py``: classe
``backends.itwallet.ItWalletBackend`` (nome backend ``OpenID4VP``, scritto dal
generatore config-api).

Aggiunge al backend upstream:

- guard persona giuridica: con scope ``legal_entity`` pagina d'errore del proxy
  ``LEGAL_ENTITY_SPID_ONLY_ERROR`` (il PID del wallet è solo persona fisica, come
  CIE ed eIDAS); controllato per primo;
- guard collaudo: ``config["itwallet_access"] = {"test_only": bool,
  "allowed_client_ids": [...]}``. Con ``test_only`` (ambiente collaudo/lab, il
  wallet accetta credenziali di prova) passano solo ``__spid_verifica__`` e i
  client in lista (il generatore ci mette ``__admin_test__`` e i client con
  ``allow_test_idps``), gli altri -> ``ITWALLET_TEST_ONLY_ERROR``. Chiave
  assente = produzione, tutti ammessi. Vale anche per l'URL di login aperto a
  mano: ``start_auth`` è l'unico ingresso, perché il ``PreRequestHandler`` di
  pyeudiw 2.9.0 risponde 400 senza ``context.target_frontend``, che SATOSA
  imposta solo nel routing da un frontend (richiesta OIDC). Se un aggiornamento
  di pyeudiw cambia pre-request, ricontrollare;
- stessi due guard ripetuti al completamento (callback verso SATOSA): SATOSA
  tiene ``SESSION_ID`` nello stesso cookie ``satosa_state`` attraverso una nuova
  authorization OIDC ma sostituisce la richiesta salvata. Senza ricontrollo, un
  flusso wallet avviato da /verifica (ammesso) e completato dopo aver aperto il
  login di un applicativo di produzione nello stesso browser consegnerebbe
  l'identità di prova a quell'applicativo (idem persona fisica a una richiesta
  ``legal_entity``);
- ``place_of_birth``: la credenziale PID lo porta come oggetto
  (``{"locality": "Roma", ...}``), il mapper SATOSA lo copia così com'è
  (``[{"locality": "Roma"}]`` sul claim OIDC). Lo appiattiamo alla ``locality``
  nel callback verso SATOSA (vedi ``_auth_callback_to_satosa``).

Correzioni di interoperabilità con pyeudiw 2.15.0 (trovate col
wallet-conformance-test di PagoPA, che usa le librerie del wallet IO). Da
ricontrollare a ogni aggiornamento di pyeudiw: se upstream le corregge, vanno
tolte.

- ``request_uri`` con ``?state=<id sessione>`` (``_request_uri_with_state``): il
  ``RequestHandler`` in GET cerca la sessione da ``state`` nella query, ma il
  ``PreRequestHandler`` pubblica l'URI senza. Le specifiche (RPR-08) vogliono che
  il wallet chiami ``request_uri`` così com'è, quindi l'id va già dentro;
- ``ItWalletFederationHandler``: entity configuration con ``iss``/``sub`` =
  entity ID semplice (``config["entity_id"]``), senza il prefisso
  ``openid_federation:`` che resta solo nel ``client_id`` OpenID4VP; trust anchor
  senza chiavi configurate letto dalla sua entity configuration (il ramo upstream
  indicizza male la risposta e fallisce sempre);
- ``http_get_async`` di pyeudiw sostituisce ``httpc_params["session"]["timeout"]``
  con un oggetto aiohttp nel dict condiviso col chiamante: le richieste sync
  successive (``requests``) falliscono. Lo chiamiamo con una copia.
"""

import copy
import functools
import logging
from urllib.parse import urlencode, urlsplit

from pyeudiw.federation.statements import get_entity_configurations
from pyeudiw.jwt.utils import decode_jwt_payload
from pyeudiw.satosa.backends.openid4vp.endpoints import pre_request_endpoint
from pyeudiw.satosa.backends.openid4vp.openid4vp import OpenID4VPBackend
from pyeudiw.tools import utils as pyeudiw_utils
from pyeudiw.trust.exceptions import UnknownTrustAnchor
from pyeudiw.trust.handler.federation import FederationHandler

from ..proxy_errors import render_proxy_error
from ..spidsaml2 import (
    LEGAL_ENTITY_SPID_ONLY_ERROR,
    VERIFICA_CLIENT_ID,
    _legal_entity_requested,
    _requesting_client_id,
)

logger = logging.getLogger(__name__)

# Wallet in collaudo/personalizzato (credenziali di prova) chiesto da un client
# non di test: messaggio dedicato (quello degli IdP SPID di test parla di Demo e
# validatore AgID).
ITWALLET_TEST_ONLY_ERROR = {
    "message_key": "error.itwallet_test_only",
    "troubleshoot_key": "error.itwallet_test_only.troubleshoot",
}

# Nome interno (internal_attributes.yaml) del luogo di nascita.
PLACE_OF_BIRTH_ATTRIBUTE = "placeOfBirth"


def _locality(value):
    if isinstance(value, dict):
        return value.get("locality") or None
    return value


def flatten_place_of_birth(attributes: dict) -> dict:
    """Sostituisce in ``attributes`` (interni, in place) ``placeOfBirth`` oggetto o
    lista di oggetti con la lista delle ``locality`` (stringhe, come SPID).

    Valori già stringa restano come sono; senza nessuna ``locality`` l'attributo
    è rimosso (meglio assente che un oggetto nel claim). Altri attributi intatti.
    """
    value = attributes.get(PLACE_OF_BIRTH_ATTRIBUTE)
    if value is None or isinstance(value, str):
        return attributes
    items = value if isinstance(value, list) else [value]
    flattened = [loc for loc in (_locality(item) for item in items) if loc]
    if flattened:
        attributes[PLACE_OF_BIRTH_ATTRIBUTE] = flattened
    else:
        del attributes[PLACE_OF_BIRTH_ATTRIBUTE]
    return attributes


def _request_uri_with_state(build):
    """Avvolge ``build_authorization_request_url`` del PreRequestHandler: aggiunge
    ``state`` (uuid4 per sessione, chiave della sessione nello storage) alla query
    di ``request_uri``. Parametri senza ``state`` o ``request_uri`` intatti."""

    @functools.wraps(build)
    def wrapper(scheme, params):
        request_uri = params.get("request_uri")
        state = params.get("state")
        if request_uri and state and "state=" not in (urlsplit(request_uri).query or ""):
            sep = "&" if urlsplit(request_uri).query else "?"
            params = {**params, "request_uri": f"{request_uri}{sep}{urlencode({'state': state})}"}
        return build(scheme, params)

    wrapper._itwallet_state = True
    return wrapper


def _copy_httpc_params(get_async):
    @functools.wraps(get_async)
    def wrapper(urls, httpc_params=None):
        if httpc_params is None:
            return get_async(urls)
        return get_async(urls, copy.deepcopy(httpc_params))

    wrapper._itwallet_copy = True
    return wrapper


def _install_pyeudiw_fixes():
    """Idempotente: applicato all'import del modulo (caricamento del backend)."""
    build = pre_request_endpoint.build_authorization_request_url
    if not getattr(build, "_itwallet_state", False):
        pre_request_endpoint.build_authorization_request_url = _request_uri_with_state(build)
    get_async = pyeudiw_utils.http_get_async
    if not getattr(get_async, "_itwallet_copy", False):
        pyeudiw_utils.http_get_async = _copy_httpc_params(get_async)


_install_pyeudiw_fixes()


class ItWalletFederationHandler(FederationHandler):
    """``FederationHandler`` con entity ID senza prefisso e trust anchor senza
    chiavi configurate letto dalla sua entity configuration.

    ``entity_id``: ``iss``/``sub`` della entity configuration (``client_id`` col
    prefisso ``openid_federation:`` resta nella config per il ``client_id``
    OpenID4VP). La libreria del wallet IO rifiuta un ``iss`` che non sia un URL
    https.
    """

    def __init__(self, *args, entity_id: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        if entity_id:
            self.client_id = entity_id

    def _trust_anchor_jwks(self, trust_anchor_eid: str) -> list:
        try:
            jwt = get_entity_configurations(trust_anchor_eid, self.httpc_params, False)[0]
            if isinstance(jwt, bytes):
                jwt = jwt.decode("utf-8")
            payload = decode_jwt_payload(jwt)
        except Exception as e:
            raise UnknownTrustAnchor(
                f"Cannot fetch Trust Anchor '{trust_anchor_eid}' entity configuration: {e}"
            ) from e
        if payload.get("iss") != trust_anchor_eid or payload.get("sub") != trust_anchor_eid:
            raise UnknownTrustAnchor(
                f"Trust Anchor '{trust_anchor_eid}': entity configuration with unexpected iss/sub"
            )
        return list((payload.get("jwks") or {}).get("keys") or [])

    def validate_trust_material(self, chain, trust_source):
        # Il TA e le sue chiavi le controlla il padre; qui solo il ramo "nessuna chiave".
        try:
            trust_anchor_eid = decode_jwt_payload(chain[-1]).get("iss")
        except Exception:
            trust_anchor_eid = None
        if trust_anchor_eid in self.trust_anchors and not self.trust_anchors[trust_anchor_eid]:
            keys = self._trust_anchor_jwks(trust_anchor_eid)
            if keys:
                # Cache per processo: stessa durata della config (ricaricata al reload).
                self.trust_anchors[trust_anchor_eid] = keys
        return super().validate_trust_material(chain, trust_source)


class ItWalletBackend(OpenID4VPBackend):

    def __init__(self, auth_req_callback_func, internal_attributes, config, base_url, name):
        # pyeudiw passa self.auth_callback_func agli endpoint in register_endpoints;
        # l'unico che lo chiama è get-response (fine del flusso, stesso o altro
        # dispositivo), con l'InternalData riletto dallo storage. Avvolgerlo qui
        # copre tutti i percorsi senza ridefinire endpoint upstream.
        self._satosa_auth_callback = auth_req_callback_func
        super().__init__(self._auth_callback_to_satosa, internal_attributes, config, base_url, name)

    def _auth_callback_to_satosa(self, context, internal_response):
        # La richiesta OIDC nello stato può essere cambiata dopo start_auth.
        rejected = self._guard(context, "completamento")
        if rejected is not None:
            return rejected
        flatten_place_of_birth(internal_response.attributes)
        return self._satosa_auth_callback(context, internal_response)

    def _client_allowed(self, context) -> bool:
        access = self.config.get("itwallet_access") or {}
        if not access.get("test_only"):
            return True
        client_id = _requesting_client_id(context)
        if not client_id:
            return False
        return client_id == VERIFICA_CLIENT_ID or client_id in (access.get("allowed_client_ids") or [])

    def _guard(self, context, phase: str):
        """Pagina d'errore se la richiesta OIDC corrente non può usare il wallet,
        altrimenti None. Persona giuridica controllata per prima."""
        if _legal_entity_requested(context):
            logger.warning(
                "IT-Wallet (%s) con scope legal_entity: rifiutato (solo SPID)", phase
            )
            return render_proxy_error(context, LEGAL_ENTITY_SPID_ONLY_ERROR)
        if not self._client_allowed(context):
            logger.warning(
                "IT-Wallet di collaudo (%s) per il client %r non autorizzato: rifiutato",
                phase,
                _requesting_client_id(context),
            )
            return render_proxy_error(context, ITWALLET_TEST_ONLY_ERROR)
        return None

    def start_auth(self, context, internal_request):
        rejected = self._guard(context, "avvio")
        if rejected is not None:
            return rejected
        return super().start_auth(context, internal_request)
