"""CA e certificato TLS di test per l'e2e IT-Wallet (solo test).

Scrive in /tls: ca.pem, server.cert.pem, server.key.pem, nginx.conf.
SAN: il PROXY_HOSTNAME dello stack e i tre server locali del tool di conformità.
"""
import datetime as dt
import os
import pathlib

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

out = pathlib.Path("/tls")
host = os.environ.get("PROXY_HOSTNAME", "localhost")
names = [host, "trust-anchor.wct.example.org", "wallet-provider.wct.example.org",
         "credential-issuer.wct.example.org", "rp-ta.e2e.example.org"]
now = dt.datetime.now(dt.timezone.utc)
if (out / "ca.pem").exists():
    print("tls presente"); raise SystemExit(0)

# Un solo certificato self-signed per tutti i nomi: il tool di conformità
# sostituisce lo store CA di Node con sistema + il certificato del suo trust
# anchor (tests/setup-tls.ts), quindi una CA separata non verrebbe vista.
key = ec.generate_private_key(ec.SECP256R1())
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "e2e IT-Wallet test")])
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256()))
ca = cert

pem = serialization.Encoding.PEM
(out / "ca.pem").write_bytes(ca.public_bytes(pem))
(out / "server.cert.pem").write_bytes(cert.public_bytes(pem))
(out / "server.key.pem").write_bytes(key.private_bytes(
    pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
(out / "nginx.conf").write_text(f"""
pid /tmp/nginx.pid;
error_log /dev/stderr info;
events {{}}
http {{
  client_body_temp_path /tmp/body; proxy_temp_path /tmp/proxy;
  fastcgi_temp_path /tmp/fcgi; uwsgi_temp_path /tmp/uwsgi; scgi_temp_path /tmp/scgi;
  access_log /dev/stdout;
  resolver 127.0.0.11 valid=10s;
  server {{
    listen 443 ssl;
    server_name {host};
    ssl_certificate /tls/server.cert.pem;
    ssl_certificate_key /tls/server.key.pem;
    location / {{
      set $up http://nginx:8080;
      proxy_pass $up;
      proxy_set_header Host $host;
      proxy_set_header X-Forwarded-Proto https;
      proxy_set_header X-Forwarded-For $remote_addr;
    }}
  }}
  server {{
    listen 443 ssl;
    server_name rp-ta.e2e.example.org;
    ssl_certificate /tls/server.cert.pem;
    ssl_certificate_key /tls/server.key.pem;
    location / {{
      set $up http://e2e-rp-ta:8000;
      proxy_pass $up;
    }}
  }}
}}
""")
for f in out.iterdir():
    f.chmod(0o644)
print("tls ok:", ", ".join(names))
