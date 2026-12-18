"""Trust anchor minimo per l'e2e IT-Wallet (solo test).

Fa la parte di IPZS: pubblica la propria entity configuration e, su /fetch,
lo statement subordinato del solo verifier dello stack (E2E_RP_ENTITY_ID),
con le chiavi di federazione lette dalla sua entity configuration.
HTTP sulla rete interna; il TLS lo fa il fronte dell'e2e.
"""
import base64
import http.server
import json
import os
import time
import urllib.parse
import urllib.request

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

TA_ID = os.environ["E2E_TA_ENTITY_ID"]
RP_ID = os.environ["E2E_RP_ENTITY_ID"]
# EC del verifier letta dalla rete interna (nginx), con l'Host pubblico.
RP_EC_URL = os.environ["E2E_RP_EC_URL"]
RP_HOST = os.environ.get("E2E_RP_HOST", "localhost")

key = ec.generate_private_key(ec.SECP256R1())


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


nums = key.public_key().public_numbers()
JWK = {"kty": "EC", "crv": "P-256", "alg": "ES256", "use": "sig",
       "x": b64(nums.x.to_bytes(32, "big")), "y": b64(nums.y.to_bytes(32, "big"))}
JWK["kid"] = b64(__import__("hashlib").sha256(
    json.dumps({k: JWK[k] for k in ("crv", "kty", "x", "y")}, separators=(",", ":"),
               sort_keys=True).encode()).digest())


def sign(payload: dict) -> str:
    header = {"alg": "ES256", "kid": JWK["kid"], "typ": "entity-statement+jwt"}
    signing_input = f"{b64(json.dumps(header).encode())}.{b64(json.dumps(payload).encode())}"
    r, s = decode_dss_signature(key.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{signing_input}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def claims(sub: str, jwks: dict) -> dict:
    now = int(time.time())
    return {"iss": TA_ID, "sub": sub, "iat": now, "exp": now + 3600, "jwks": jwks}


def rp_jwks() -> dict:
    req = urllib.request.Request(RP_EC_URL, headers={"Host": RP_HOST})
    with urllib.request.urlopen(req, timeout=10) as resp:
        payload = json.loads(b64d(resp.read().decode().split(".")[1]))
    if payload.get("sub") != RP_ID:
        raise ValueError(f"EC del verifier con sub {payload.get('sub')!r}, atteso {RP_ID!r}")
    return payload["jwks"]


class Handler(http.server.BaseHTTPRequestHandler):
    def reply(self, status: int, body: str, ctype: str = "application/entity-statement+jwt"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/.well-known/openid-federation":
            ec_claims = claims(TA_ID, {"keys": [JWK]})
            ec_claims["metadata"] = {"federation_entity": {
                "federation_fetch_endpoint": f"{TA_ID}/fetch",
                "organization_name": "e2e trust anchor",
                "homepage_uri": TA_ID,
                "contacts": ["e2e@example.invalid"],
                "policy_uri": TA_ID, "logo_uri": f"{TA_ID}/logo.svg",
            }}
            return self.reply(200, sign(ec_claims))
        if url.path == "/fetch":
            sub = urllib.parse.parse_qs(url.query).get("sub", [""])[0]
            if sub != RP_ID:
                return self.reply(404, json.dumps({"error": "not_found"}), "application/json")
            try:
                return self.reply(200, sign(claims(sub, rp_jwks())))
            except Exception as exc:  # noqa: BLE001
                return self.reply(502, json.dumps({"error": str(exc)}), "application/json")
        return self.reply(404, json.dumps({"error": "not_found"}), "application/json")


print(f"e2e trust anchor {TA_ID} per {RP_ID}", flush=True)
http.server.ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
