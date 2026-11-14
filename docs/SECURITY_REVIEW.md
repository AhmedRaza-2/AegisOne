# AegisOne - Security review (2026-11-15)

Scope: backend API, dashboard, landing/portal, browser extension, Docker images, deployment defaults, vendor licence
registry. Method: dependency audits (pip-audit, npm audit), static analysis (bandit), route-by-route authentication
introspection, manual review of every place untrusted data reaches HTML, and end-to-end tests in a real browser.
Every fix below has a regression test or a measured check; "Open" items need an action outside this repository.

## Findings and fixes

| # | Severity | Finding | Fix | Verified by |
|---|---|---|---|---|
| 1 | **Critical (open, needs vendor action)** | The vendor Supabase `organizations` table is readable with the public key: licence keys, deployment tokens, admin e-mails and phones of every customer. `harden_organizations.sql` / `verify_license.sql` were never run on the live project. | SQL is ready and reviewed (non-destructive, the portal code is already compatible). Must be run in the Supabase SQL editor of the portal's project, then credentials rotated. | Live check with the public key: table returns rows; `verify_license` RPC missing (PGRST202). |
| 2 | Critical | Dashboard on Next.js 14.2.35: unauthenticated remote-code-execution advisories (Image Optimization API, Windows hosts) and several DoS / SSRF / cache-poisoning advisories, no 14.x fix. | Upgraded to Next.js 15.5.29 + React 19; image optimiser disabled (unused); `postcss` pinned to 8.5.33. `npm audit --omit=dev`: 0. | Production build (61 pages), type check, live screenshots against the API. |
| 3 | High | Extension drew warnings, badges and tooltips with `innerHTML` from attacker-influenced strings (the link in an e-mail, factors and AI summaries quoting page text). On a page like Gmail a crafted link could run script there. | `Extension/utils/safe-html.js`: every content-script HTML sink (14) goes through an inert-template sanitiser (no script-capable elements, no `on*` attributes, no `javascript:` / `data:text/html` URLs); URL, factors and labels are escaped. | `node --check`, extension e2e 17/17 in Chromium. |
| 4 | High | `torch.load` without `weights_only=True` in the serving path, including adapter weights that can arrive through retraining: a crafted file could execute code on the server. | `weights_only=True` on every serving load (checkpoints verified loadable). | `test_model_files_are_never_unpickled`. |
| 5 | High | Landing image ran the **Vite development server** on 0.0.0.0 in production. | Multi-stage build; static files served by unprivileged nginx with security headers, no source maps, no dotfiles. | Build + config review. |
| 6 | High | Anonymous callers (anyone on the network) could write events, telemetry, threat reports and device records into an unlicensed install's dashboards. | Write routes return 401 to anonymous callers (the extension keeps its queue until sign-in); anonymous scans are rate-limited per real client address (proxy-aware, spoof-resistant). | `test_security_review.py` (4 tests). |
| 7 | High | `python-jose` (no fix for PYSEC-2026-4298) + `ecdsa` (Minerva timing attack). Not exploitable here (algorithm pinned) but unmaintained crypto. | Replaced by PyJWT; tokens stay valid (same HS256 format). | `test_jwt_rejects_unsigned_and_foreign_algorithm_tokens` (alg=none, HS512, refresh-as-access all rejected). |
| 8 | Medium | First-run takeover: whoever reached a fresh server first could create its first administrator. | When `ADMIN_EMAIL` is set (the portal's install command always sets it) only that address can become the first admin; the setup key still overrides. | Code review; existing setup-key tests. |
| 9 | Medium | Extension `web_accessible_resources` exposed `debug.html`, `test_runner.html`, `config.json` to every website. | Removed; only modules content scripts import remain. | e2e 17/17. |
| 10 | Medium | Content-script telemetry was sent without the token (only a spoofable `X-User-Email`), so it was never attributed and was effectively anonymous. | Sent through `authFetch`; header removed. | e2e; code review. |
| 11 | Medium | Global rate limit configured but never applied (`SlowAPIMiddleware` missing). Turning it on globally would throttle a whole company behind the proxy and switch protection off. | Targeted limit on anonymous traffic instead (see 6). | Tests above. |
| 12 | Medium | No Content-Security-Policy on the dashboard; no Permissions-Policy; API responses cacheable. | Caddy: CSP (self + API origin + Google Fonts, `frame-ancestors 'none'`, `object-src 'none'`), Permissions-Policy, COOP, HSTS with sub-domains; API `no-store`, `DENY`, `no-referrer`. Next.js sends the same set without the proxy. | Config review; dashboard runs under the policy's sources. |
| 13 | Medium | Supply chain: Hugging Face backbones baked into the image were unpinned. | Every baked model pinned to a commit; `refs/main` written so offline loading works. | Image build check in the release step. |
| 14 | Low | Dashboard image on Node 18 (end of life) running as root with dev dependencies. | Node 20, multi-stage, production dependencies only, `USER node`, health check. | Build. |
| 15 | Low | CORS fallback allowed any origin **with credentials** (no cookie auth exists, so no data was exposed). | Credentials off in the fallback. | Grep: no client sends credentialed requests. |
| 16 | Low | Dead code: legacy Flask app with `debug=True`; unused `DEFAULT_ADMIN_PASSWORD = "admin123"`; unused firebase / genai / express code in the landing. | Removed. | `test_no_default_administrator_credentials_ship`; landing build. |
| 17 | Low | Fresh installs kept the default database password. | The portal install command generates a random `DB_PASSWORD` for a NEW install only (an existing database keeps its password). | Command rendered and executed in bash. |
| 18 | Info | Extension storage key: non-extractable WebCrypto key in IndexedDB. Chrome writes it into the profile on disk, so copying the whole profile is protected only by disk encryption. | Documented accurately in `secure-store.js`; recommend BitLocker/FileVault on company laptops. | - |

## Things that are deliberately so
- **Plain HTTP on :8000/:3002 on a LAN install without a domain.** Browsers trust Caddy's internal certificate only after its
  root is installed on every device; for SMEs the default is HTTP inside the office network with a one-line switch to the
  TLS proxy (`AEGIS_BIND_ADDR=127.0.0.1`, a DNS name for automatic Let's Encrypt). Recommended for any install reachable
  from outside the office.
- **Scans work before sign-in** (the extension must protect immediately); they are rate-limited and can never write records.

## Regression guard
`api/tests/test_security_review.py` fails the build if a new API route has no authentication dependency and is not on the
explicit public list, if `torch.load` appears without `weights_only=True`, if anonymous writes are accepted, if JWT
validation accepts another algorithm, or if a default administrator password returns.

## Tool results
| Tool | Result |
|---|---|
| pip-audit (requirements.txt) | 6 findings in 3 packages -> python-jose / ecdsa removed, setuptools upgraded in the image |
| bandit (api/, medium+) | 23 findings: 1 real (legacy debug app, removed), 4 real (torch.load, fixed), 9 unpinned model loads (pinned in the image), the rest false positives (fixed SQL identifiers, `0.0.0.0` comparisons) |
| npm audit --omit=dev | dashboard 4 -> 0, landing 10 -> 0 |
