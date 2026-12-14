# AegisOne architecture

AegisOne is an on-premises phishing defence. Employees use a browser extension; a server on the organisation's own
network does the scoring and keeps the data.

## Parts

```
 Employee browser                      Organisation server (Docker Compose)
 +------------------+   HTTP/HTTPS    +---------------------------------------------+
 | Chrome extension | --------------> | backend    FastAPI + the models   :8000     |
 | (Manifest V3)    | <-------------- | dashboard  Next.js                :3002     |
 +------------------+    verdict      | db         PostgreSQL 16                    |
                                      | db-backup  daily dump                       |
                                      | proxy      Caddy, HTTPS      :443 and :8443 |
                                      +---------------------------------------------+
 Vendor side (internet): website and licence portal (React + Vite, Supabase).
```

| Folder | Role |
|---|---|
| `Extension/` | Scans links, pages, WhatsApp Web messages, forms, images and downloads; shows warnings |
| `api/` | Accounts, scanning, policies, incidents, awareness training, reports, chat, organisation retraining |
| `AIML/` | The networks the server loads, and the code that trained and evaluated them |
| `frontend/dashboard/` | Admin, supervisor and employee views |
| `frontend/landing/` | Vendor website, registration and licence keys |
| `deploy/` | Caddy configuration |

## Models

| Input | Model | Base network |
|---|---|---|
| Links | URL v10 | `thenlper/gte-small` + character CNN |
| Login pages | Page model P1 | same design, reads the address and a short page summary |
| English e-mail, SMS, chat | Message model M1 | `BAAI/bge-small-en-v1.5` + counted facts |
| Roman Urdu and Urdu | Message model M1-RU | `intfloat/multilingual-e5-small` |
| Screenshots | Image model | EfficientNet-B3, with OCR and QR decoding |
| Files | Structure and macro analysis | extracted text and links go to the models above |

Also loaded: the v7 URL network (DistilBERT), which organisation retraining of the link detector updates and which
`AEGIS_URL_ENGINE=v7` can switch back to; and small e-mail and text heads that score messages if M1 is absent and
can be retrained per organisation. An admin may switch on an open-source second opinion for links.

## How one verdict is made

1. The extension sends what it saw to the server (`/analyze/url`, `/analyze/text`, `/analyze/email`,
   `/analyze/image`, `/analyze/download_url`, `/scan/whatsapp/batch`).
2. `api/services/model_orchestrator.py` runs the models for that input. Brand rules, a popular-sites list and safety
   rules correct what the networks are weak at.
3. For web pages, the contextual risk engine and decision policy turn the signals into one score and one action:
   allow, warn or block. See [DECISION_PIPELINE.md](DECISION_PIPELINE.md).
4. The result goes back with plain-language reasons. Events are stored for the dashboard.

## Onboarding

1. The organisation registers on the vendor website and receives its licence values.
2. An administrator starts the server with Docker Compose and completes the setup wizard on the dashboard.
3. Employees download the extension from the dashboard. The package carries the server's address and identity.

Addresses, environment variables, licensing and backups: [DEPLOYMENT_AND_OPERATIONS.md](DEPLOYMENT_AND_OPERATIONS.md).
