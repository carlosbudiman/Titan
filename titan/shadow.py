"""Shadow IT discovery: third-party services hiding behind a target's own domain.

A modern app is a thin shell over SaaS: a Supabase project, a Firebase tenant, a bucket,
an auth provider, a payment gateway. They rarely appear in DNS for the marketing domain,
but their hostnames and keys are in the JavaScript bundle, the headers and the cookies.

`scan_text()` finds them deterministically; `scan_host()` classifies one hostname. The
tool layer records what is found as assets plus an observation, so it lands in
enumeration, artifacts and the report like any other evidence.
"""
from __future__ import annotations

import re

# provider -> (pattern, tenant group index, kind of tenant)
PROVIDERS: list[tuple[str, str, int]] = [
    ("supabase", r"([a-z0-9]{20})\.supabase\.(?:co|in)", 1),
    ("firebase-rtdb", r"([a-z0-9-]+)\.firebaseio\.com", 1),
    ("firebase-app", r"([a-z0-9-]+)\.firebaseapp\.com", 1),
    ("firebase-web", r"([a-z0-9-]+)\.web\.app", 1),
    ("firebase-storage", r"([a-z0-9-]+)\.appspot\.com", 1),
    ("gcs", r"storage\.googleapis\.com/([a-z0-9._-]+)", 1),
    ("gcs-bucket", r"([a-z0-9._-]+)\.storage\.googleapis\.com", 1),
    ("s3-virtual", r"([a-z0-9.-]+)\.s3[.-][a-z0-9-]*\.amazonaws\.com", 1),
    ("s3-path", r"s3[.-][a-z0-9-]*\.amazonaws\.com/([a-z0-9.-]+)", 1),
    ("azure-blob", r"([a-z0-9]+)\.blob\.core\.windows\.net", 1),
    ("azure-app", r"([a-z0-9-]+)\.azurewebsites\.net", 1),
    ("heroku", r"([a-z0-9-]+)\.herokuapp\.com", 1),
    ("vercel", r"([a-z0-9-]+)\.vercel\.app", 1),
    ("netlify", r"([a-z0-9-]+)\.netlify\.app", 1),
    ("cloudflare-workers", r"([a-z0-9-]+)\.workers\.dev", 1),
    ("cloudflare-pages", r"([a-z0-9-]+)\.pages\.dev", 1),
    ("cloudflare-r2", r"([a-z0-9-]+)\.r2\.dev", 1),
    ("digitalocean-spaces", r"([a-z0-9-]+)\.digitaloceanspaces\.com", 1),
    ("backblaze-b2", r"([a-z0-9-]+)\.backblazeb2\.com", 1),
    ("cloudfront", r"([a-z0-9]+)\.cloudfront\.net", 1),
    ("algolia", r"([a-z0-9]+)-dsn\.algolia\.net", 1),
    ("sentry", r"([a-f0-9]+)\.ingest\.sentry\.io", 1),
    ("auth0", r"([a-z0-9-]+)\.(?:[a-z]{2,6})\.auth0\.com", 1),
    ("okta", r"([a-z0-9-]+)\.okta\.com", 1),
    ("clerk", r"([a-z0-9-]+)\.clerk\.accounts\.dev", 1),
    ("cognito", r"cognito-idp\.[a-z0-9-]+\.amazonaws\.com/([a-z0-9-]+_[a-z0-9]+)", 1),
    ("segment", r"api\.segment\.io", 0),
    ("mixpanel", r"api(?:-js)?\.mixpanel\.com", 0),
    ("amplitude", r"api2?\.amplitude\.com", 0),
    ("stripe", r"api\.stripe\.com", 0),
    ("paypal", r"api(?:-sandbox)?\.paypal\.com", 0),
    ("xendit", r"api\.xendit\.co", 0),
    ("midtrans", r"api(?:-sandbox)?\.midtrans\.com", 0),
    ("twilio", r"api\.twilio\.com", 0),
    ("sendgrid", r"api\.sendgrid\.com", 0),
    ("mailgun", r"api(?:\.eu)?\.mailgun\.net", 0),
    ("postmark", r"api\.postmarkapp\.com", 0),
    ("fastly", r"([a-z0-9-]+)\.fastly\.net", 1),
]

# a secret sitting next to the URL is what makes it a finding rather than a stack note
SECRET_PATTERNS = [
    ("supabase-anon-key", r"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("firebase-api-key", r"AIza[0-9A-Za-z_-]{35}"),
    ("aws-access-key", r"AKIA[0-9A-Z]{16}"),
    ("gcp-key", r'"type"\s*:\s*"service_account"'),
    ("stripe-live-key", r"sk_live_[0-9a-zA-Z]{20,}"),
    ("algolia-admin-key", r'"adminKey"\s*:\s*"[a-f0-9]{32}"'),
    ("generic-bearer", r"Bearer\s+[A-Za-z0-9._-]{20,}"),
]

COMPILED = [(name, re.compile(pat, re.I), grp) for name, pat, grp in PROVIDERS]
SECRETS = [(name, re.compile(pat)) for name, pat in SECRET_PATTERNS]


def scan_text(text: str, limit: int = 40) -> list[dict]:
    """Every third-party service reference found in `text` (HTML, JS, headers)."""
    body = text or ""
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for name, rx, grp in COMPILED:
        for m in rx.finditer(body):
            host = (m.group(0) if grp == 0 else f"{m.group(grp)}").strip().lower()
            if grp == 0:
                host = m.group(0).lower()
                tenant = ""
            else:
                tenant = m.group(grp).lower()
                host = m.group(0).lower()
            if not host or (name, host) in seen:
                continue
            seen.add((name, host))
            start = max(0, m.start() - 60)
            out.append({
                "provider": name,
                "host": host,
                "tenant": tenant,
                "evidence": body[start:m.end() + 60].replace("\n", " ")[:220],
            })
            if len(out) >= limit:
                return out
    return out


def scan_secrets(text: str) -> list[dict]:
    body = text or ""
    found = []
    for name, rx in SECRETS:
        for m in rx.finditer(body):
            found.append({"kind": name, "match": m.group(0)[:64],
                          "evidence": body[max(0, m.start() - 50):m.end() + 50].replace("\n", " ")[:200]})
            break
    return found


def scan_host(host: str) -> dict | None:
    """Classify a single hostname, e.g. when enumeration surfaces one."""
    h = (host or "").strip().lower().split("://")[-1].split("/")[0]
    if not h:
        return None
    for name, rx, grp in COMPILED:
        m = rx.fullmatch(h) if grp == 0 else rx.search(h)
        if m:
            return {"provider": name, "host": h,
                    "tenant": (m.group(grp).lower() if grp else "")}
    # a CNAME-style guess for the common "<tenant>.<vendor>" shape
    if h.endswith(".supabase.co"):
        return {"provider": "supabase", "host": h, "tenant": h.split(".")[0]}
    return None


def summarise(found: list[dict], secrets: list[dict]) -> str:
    if not found and not secrets:
        return "no third-party service references found"
    bits = [f"{f['provider']}:{f['tenant'] or f['host']}" for f in found[:8]]
    line = f"{len(found)} service reference(s): " + ", ".join(bits)
    if secrets:
        line += " | secret material: " + ", ".join(s["kind"] for s in secrets)
    return line
