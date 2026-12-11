# AegisOne

AegisOne is an on-premises phishing defence for organisations. A browser extension checks the links, pages, messages,
images and downloads an employee meets. A server on the organisation's own network scores them with AI models and
keeps the results. A dashboard lets admins and supervisors act on them, and gives everyone encrypted chat.

## What is in this repository

| Folder | What it is |
|---|---|
| `api/` | Backend: FastAPI, async SQLAlchemy on PostgreSQL, the model orchestrator, alerts, integrations and tests |
| `frontend/dashboard/` | Organisation dashboard (Next.js 15): admin, supervisor and employee views, secure chat |
| `frontend/landing/` | Vendor website and licence portal (React + Vite) |
| `frontend/shared-assistant/` | The help assistant widget used by both frontends |
| `Extension/` | Chrome extension (Manifest V3) |
| `AIML/` | Model training and evaluation code (URL, page, message, e-mail and image models) |
| `supabase/` | Vendor-side edge function for the assistant |
| `deploy/` | Caddy configuration for HTTPS |
| `scripts/` | Model download, image build and push, evaluation helpers |
| `docs/` | Architecture, models, deployment, security review and test reports |

## Running it

The Docker images on Docker Hub contain the model weights, so a server needs only Docker:

```bash
docker compose -f docker-compose.prod.yml up -d
```

| Address | What |
|---|---|
| `http://<server>:3002` | Dashboard |
| `http://<server>:8000` | API (used by the dashboard and the extension) |
| `https://<server>` and `https://<server>:8443` | The same, over HTTPS through Caddy |

`<server>` can be `localhost`, the PC name, a LAN IP or a domain. The first visit opens the setup wizard. Employees
install the browser extension from their dashboard. The download carries the server's address and
identity, so it signs in by itself. Environment variables, licensing, backups and the server-address flow are in
[docs/DEPLOYMENT_AND_OPERATIONS.md](docs/DEPLOYMENT_AND_OPERATIONS.md).

To build from source instead, fetch the model weights first. They are too large for git and are attached to the
GitHub release [`models-2026-11-30`](https://github.com/AhmedRaza-2/AegisOne/releases/tag/models-2026-11-30):

```bash
python scripts/download_models.py        # SHA-256 checked, placed where the server loads them
docker compose up -d --build
```

## How it works

- **Detection.** Each input goes to the models made for it:
  - URL model v10;
  - page model P1 (the page's own structure, such as forms and where they post);
  - message model M1, plus M1-RU for Roman Urdu and Urdu;
  - e-mail model;
  - image model (EfficientNet-B3 with OCR).

  A contextual risk engine combines them with brand, reputation and organisation-policy signals into one decision with
  plain-language reasons. See [docs/MODEL_CARDS.md](docs/MODEL_CARDS.md) and
  [docs/DECISION_PIPELINE.md](docs/DECISION_PIPELINE.md).
- **Extension.** It scans pages, links, WhatsApp Web messages, forms and downloads, and reports events to the server.
  If the server moves to a new address, the extension finds it again: through dashboards the employee opens, the
  server's PC name, or `localhost`. It only follows a server that proves its identity with a signed challenge.
- **Chat.** Messages are end-to-end encrypted (ECDH P-256 + AES-256-GCM). Each user has one key, backed up on the
  server encrypted with their password, so the same history opens on any browser and at any address, including plain
  HTTP.
- **Organisation learning.** Admins review reports, and the models can be retrained on the organisation's own
  confirmed cases.

More detail: [docs/PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md) and
[docs/MODEL_ARCHITECTURE.md](docs/MODEL_ARCHITECTURE.md).

## Tests

```bash
python -m pytest api/tests --ignore=api/tests/live      # backend
cd frontend/dashboard && npx tsc --noEmit                # dashboard type check
python -m uvicorn api.main:app --port 8765               # extension, in a real browser: start an API, then
PYTHONPATH=. python Extension/tests/e2e_extension.py
```

Results and methodology: [docs/TEST_REPORT.md](docs/TEST_REPORT.md) and
[docs/BENCHMARK_METHODOLOGY.md](docs/BENCHMARK_METHODOLOGY.md).

## Not in this repository

- **Model weights**: in the GitHub release above and inside the Docker images.
- **Training and evaluation datasets**: third-party corpora under their own licences. The scripts in `AIML/eval/`
  rebuild them.
- **`.env` files**: copy the `.env.example` next to each one and fill in your own keys.
- **Presentations** and per-organisation adapters created at run time.
