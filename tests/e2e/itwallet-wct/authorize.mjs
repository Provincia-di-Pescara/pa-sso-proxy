#!/usr/bin/env node
// authorize_request_script del tool di conformità: apre /verifica come un
// browser, sceglie IT-Wallet nella discovery e stampa l'URL di autorizzazione
// OpenID4VP (quello del QR / del redirect same-device). Solo stderr per il log.
const BASE = process.env.E2E_PUBLIC_BASE || "https://localhost";
const UA = process.env.E2E_UA || "Mozilla/5.0 (X11; Linux x86_64) e2e";
const jar = new Map();
const log = (m) => process.stderr.write(`[authorize] ${m}\n`);

async function get(url) {
  const host = new URL(url).host;
  const cookies = jar.get(host) || {};
  const res = await fetch(url, {
    redirect: "manual",
    headers: {
      "User-Agent": UA,
      Cookie: Object.entries(cookies).map(([k, v]) => `${k}=${v}`).join("; "),
    },
  });
  for (const c of res.headers.getSetCookie()) {
    const [kv] = c.split(";");
    const i = kv.indexOf("=");
    cookies[kv.slice(0, i).trim()] = kv.slice(i + 1).trim();
  }
  jar.set(host, cookies);
  return res;
}

// &amp; per ultimo: prima trasformerebbe "&amp;#39;" in "'" (doppia decodifica).
const unescape = (s) => s.replace(/&#x2F;/g, "/").replace(/&#39;/g, "'").replace(/&amp;/g, "&");

let url = `${BASE}/verifica/start?level=2`;
for (let step = 0; step < 15; step++) {
  const res = await get(url);
  const loc = res.headers.get("location");
  log(`${res.status} ${url.split("?")[0]}${loc ? " -> " + loc.slice(0, 120) : ""}`);
  if (loc) {
    const next = new URL(loc, url);
    if (!/^https?:$/.test(next.protocol)) {
      process.stdout.write(next.href + "\n");
      process.exit(0);
    }
    if (next.pathname.includes("/disco") && next.searchParams.get("return")) {
      // Tab IT-Wallet della discovery: login_url del backend, non il return SPID.
      url = new URL("/Saml2/disco?entityID=wallet", url).href;
      log(`discovery -> wallet`);
    } else {
      url = next.href;
    }
    continue;
  }
  const text = await res.text();
  if (res.status >= 400) {
    log(text.slice(0, 2000));
    process.exit(1);
  }
  const m = text.match(/(?:haip-vp|openid4vp|eudi-openid4vp|haip):\/\/[^"'\s<>]+/);
  if (m) {
    const out = unescape(m[0]);
    process.stdout.write(out + "\n");
    process.exit(0);
  }
  log(text.slice(0, 3000));
  process.exit(1);
}
log("troppi passaggi");
process.exit(1);
