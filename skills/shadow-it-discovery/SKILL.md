---
name: shadow-it-discovery
description: Invoke this skill when mapping the third-party services and tenants a target silently depends on.
---

# Shadow IT discovery

Shadow IT is everything the client uses but does not advertise: a Supabase project behind
the marketing site, a Firebase tenant, an S3 bucket with the mobile APK, an auth provider,
a payment gateway, a mail relay, an analytics key. They are rarely in DNS for the primary
domain — they are in the JavaScript, the headers, the cookies, the mobile config and the
certificates.

The goal of this skill is a **classified inventory with evidence**, not a scan dump. A
provider name is an observation. A tenant you can read data from, unauthenticated, is a
finding.

---

## Boundaries

| Allowed | Prohibited |
|---|---|
| Reading what the target itself serves (HTML, JS, sourcemaps, headers, cookies, DNS, certs) | Logging in to, or enumerating, another customer's tenant |
| Unauthenticated checks of the client's own tenant (bucket listing, REST select, config read) | Brute forcing project refs, buckets or tenant names |
| Recording findings and proposing scope additions for the operator | Testing vendor infrastructure or third-party SaaS control planes |
| Comparing a tenant's data to the client's stated scope | Writing, deleting or modifying anything in a discovered tenant |

A discovered host is **not** automatically in scope. If it belongs to the client it may be
testable; if it belongs to a vendor (Supabase's API, an analytics endpoint, a CDN) it is
infrastructure and out of scope. Record it, mark which is which, and let the operator
approve with `Scope → Discovered` or `Sync discovered`.

---

## Workflow

### 1. Collect the surfaces that leak dependencies

- homepage and every linked script (`<script src>`, module imports, chunks)
- sourcemaps (`*.js.map`) — they often carry the original env names
- `/robots.txt`, `/sitemap.xml`, `/.well-known/` (security.txt, apple-app-site-association,
  assetlinks.json — the last two name Android/iOS bundle ids)
- response headers (`server`, `x-powered-by`, `via`, `cf-ray`, `x-vercel-id`), cookies
  (domain-scoped to a vendor), CSP `connect-src` / `script-src`
- DNS: CNAMEs (`app.example.com → example.herokuapp.com`), MX, TXT (SPF includes name the
  mail provider), NS delegation to a SaaS DNS
- certificate SANs — adjacent names the org did not publish
- mobile/app config endpoints (`/config.json`, `/env.js`, `/static/js/config*.js`)

### 2. Extract deterministically

Call the `shadow_scan` tool with the URL (it reads the recorded response) or with the raw
text. It recognises ~35 providers and their tenant identifiers, records each as a service
asset, and writes one observation with the evidence. Do not hand-grep what the tool already
classifies; use grep only to find *more surfaces* to feed it.

### 3. Classify what you found

| Provider | Tenant is | What to check (read-only) |
|---|---|---|
| supabase | 20-char project ref | `https://<ref>.supabase.co/rest/v1/?apikey=<anon>` — does it list tables? is RLS off? |
| firebase-rtdb | project id | `https://<id>.firebaseio.com/.json` — readable without auth? |
| firebase-app / web | project id | `/__/firebase/init.json`; auth domain enumeration |
| s3-* / gcs / azure-blob / r2 | bucket name | `GET /?list-type=2`, `?prefix=`, ACL public-read |
| heroku / vercel / netlify / workers | app name | is it the client's app or a stale preview? |
| auth0 / okta / clerk / cognito | tenant | which callback URLs are registered; is signup open |
| stripe / paypal / xendit / midtrans | — | publishable key only; live secret = critical |
| algolia | app id | search-only key is normal; admin key is critical |
| segment / mixpanel / amplitude | — | write keys allow event injection |
| sendgrid / mailgun / postmark | — | API keys allow mail from the client's domain |
| sentry | project id | DSN allows event injection; source maps may leak code |

Anything the app can read anonymously is evidence; anything that requires a credential you
were not given is a dead end — say so and move on.

### 4. Decide observation vs finding

- **Observation**: provider present, tenant identified, access denied or not applicable.
- **Finding**: data readable unauthenticated, public bucket listing, open signup on an
  identity provider that issues tokens for the client's domain, live secret key in a bundle.
  Cite the exact request and a response excerpt (length, first keys) — never a screenshot of
  a provider's marketing page.

### 5. Record, then propose

Every discovered tenant becomes a service asset with `provider` and `tenant`. If it is the
client's own asset, raise it for scope approval rather than testing it silently. If it is
vendor infrastructure, note it as out of scope so nobody wastes an intent on it.

---

## Pitfalls

- An `anon` Supabase key in a bundle is normal operation, not a finding. The finding is data
  reachable with it.
- A 403 from a bucket is an answer: record it as "private" and stop.
- Do not treat the presence of a CDN (`cloudfront`, `fastly`, `cloudflare`) as shadow IT —
  that is infrastructure, and it is filtered by the tool's classifier.
- Never enumerate tenants that don't match the client's naming or ownership evidence; that
  is testing someone else's customer.
- Sourcemaps are the highest-yield artefact and are often forgotten. Check every `.js` for a
  `.js.map` sibling before concluding the bundle is opaque.
- If a dependency looks like a *stale* deployment (preview URL, old project), say so — a dead
  tenant is still an attack surface if it holds a copy of production data.
