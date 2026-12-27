# Dellivery NDR Rescue

### AI-assisted failed-delivery recovery and operations

**Recover failed deliveries. Reduce avoidable RTO. Keep customers connected.**

Dellivery NDR Rescue is a backend-driven operations platform for managing Non-Delivery Reports (NDRs), customer recovery conversations, and delivery-recovery workflows. It connects shipment events from a Transport Management System (TMS) with a live operations dashboard and authenticated operator controls.

The current project is a functional implementation undergoing production-readiness validation. It is not a claim of measured production savings or a deployed customer service.

> **Implementation boundary:** The current agent uses rule-based intent matching and response templates. TMS integration is configured through an external API, and development/testing should use an authorized sandbox. A production WhatsApp Business deployment, production TMS write-back, and public production deployment have not been established.

## Why it exists

Failed delivery attempts create manual follow-up work and can increase the risk of a shipment being returned to origin (RTO). The platform aims to organize that recovery process by bringing NDR records, customer conversations, and operator intervention into one workflow.

The motivating challenge scenario provides assumptions of 2,000 D2C brands, an 18% first-attempt failure rate, and INR 150–200 estimated RTO cost per shipment. These are scenario assumptions, not independently verified industry statistics or measured results from this application.

## Capabilities

- **NDR ingestion:** Fetch paginated open NDR events from the configured TMS and persist them.
- **Shipment operations view:** Review shipment records, search/filter AWBs, and inspect operational details in the dashboard.
- **Recovery conversations:** Store conversation history linked to NDR records; classify common requests and generate templated replies.
- **Human intervention:** Take over, resume, or close an open conversation from the dashboard.
- **TMS coordination:** The client implements shipment lookup, pincode checks, reattempt scheduling, address updates, COD-to-prepaid conversion, RTO, and opt-out operations. Use only authorized sandbox shipments when validating writes.
- **Operational metrics:** Dashboard values are loaded from backend endpoints. RTO-related cost avoidance is explicitly an estimate, not a verified cost report.
- **Authentication:** One configured administrator account, revocable database-backed sessions, CSRF protection, login throttling, and separate bearer-token access for evaluation routes.

Intent matching currently uses keyword/rule patterns rather than a hosted LLM. Language-specific response templates and the supported patterns are implementation details, not a claim of unrestricted multilingual understanding.

## Architecture

```text
TMS API
  -> NDR ingestion / evaluation workflow
  -> FastAPI services
  -> SQLAlchemy models and database
  -> authenticated REST APIs
  -> HTML, CSS, and JavaScript operations dashboard
```

| Layer | Technology |
| --- | --- |
| Backend | Python 3.13, FastAPI |
| Validation | Pydantic |
| Persistence | SQLAlchemy; SQLite for local/single-instance use, PostgreSQL required on Vercel |
| Frontend | Local HTML, CSS, JavaScript, and SVG assets |
| Integration | Configurable TMS REST API |
| Authentication | Scrypt password hashes, HMAC-signed cookies, database session records |
| Tests | Pytest |
| Container | Docker |

SQLite is the default for local development and is suitable only for a small, single-instance deployment with persistent storage. Vercel deployments require an external persistent PostgreSQL database; the application rejects SQLite there because serverless filesystem storage is not durable or shared across instances.

## Getting started

Run these commands from the `backend` directory. Python 3.13 is used by the Docker image.

### 1. Create an environment and install dependencies

```powershell
py -3.13 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 2. Generate authentication secrets

Generate the password hash with the interactive tool. It prompts for the password without echoing it and requires at least 12 characters:

```powershell
python -m app.auth_tools
```

Generate a session secret and a separate evaluation token. Run the command separately for each value:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put the generated values and authorized TMS credentials in an untracked `.env` file:

```text
APP_ENV=development
ADMIN_USERNAME=your-operator-name
ADMIN_PASSWORD_HASH=<output from app.auth_tools>
SESSION_SECRET=<random secret, at least 32 bytes>
EVALUATION_API_TOKEN=<different random token, at least 32 bytes>
TMS_BASE_URL=<authorized sandbox API base URL>
TMS_API_KEY=<authorized sandbox API key>
```

Never commit `.env`, plaintext passwords, API keys, or session/evaluation secrets. Git ignores `.env`; Docker excludes `.env` and `.env.*` from its build context.

### 3. Start the service

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/dashboard>. Unauthenticated requests are redirected to the sign-in page at `/login`.

The local database defaults to `./ndr_rescue.db`. Set `DATABASE_URL` to use a different database. Tests override this setting and use a temporary database.

## Authentication and route access

All routes are protected by default except the health check, login endpoints, and non-sensitive static assets.

- **Administrator session:** The operator signs in at `GET /login` and submits credentials to `POST /auth/login`. The cookie is HTTP-only, SameSite=Lax, and expires after eight hours. It is Secure whenever `APP_ENV` is not `development`.
- **Server-side validation:** The cookie contains a signed opaque session identifier; the database stores a hash of that identifier and supports expiry and revocation.
- **CSRF and origin checks:** Browser `POST`, `PUT`, `PATCH`, and `DELETE` operations require a same-origin request and a session-derived `X-CSRF-Token`.
- **Login throttling:** Five failures in a 15-minute window trigger a 15-minute lockout scoped to the configured administrator and connecting client address. Configure reverse proxies so source-address handling is trustworthy.
- **Evaluation API:** `/api/eval/*` requires `Authorization: Bearer <EVALUATION_API_TOKEN>`. Evaluation credentials are separate from browser sessions and must never be placed in dashboard code.
- **Fail-closed configuration:** In production mode, the app refuses to start if `ADMIN_USERNAME`, a valid `ADMIN_PASSWORD_HASH`, or a session secret of at least 32 bytes is missing or invalid. Evaluation routes return `503` if a separate token of at least 32 bytes is not configured.

Public routes:

- `GET /health` — intentionally public for platform health checks.
- `GET /login` and `POST /auth/login` — needed to establish an administrator session.
- Non-sensitive local static assets — dashboard styles, scripts, and illustrations; the dashboard HTML itself is protected.
- Unauthenticated `GET /` redirects to login. `POST /auth/logout` is **not** public; it requires a valid session and CSRF token.

This is a single-administrator implementation. It does not include account provisioning, roles, MFA, per-operator identity, or general API rate limiting. Use HTTPS, runtime secret management, and appropriate upstream protections before any internet-facing deployment.

## API overview

| Route | Purpose | Access |
| --- | --- | --- |
| `GET /` | Service landing response; redirects unauthenticated users to login | Administrator |
| `GET /health` | Process health check | Public |
| `GET /login`, `POST /auth/login` | Administrator sign-in | Public |
| `GET /auth/session`, `POST /auth/logout` | Session CSRF token and logout | Administrator |
| `GET /dashboard` | Operations dashboard | Administrator |
| `GET /api/overview` | Dashboard metrics | Administrator |
| `GET /api/ndr` | NDR shipment records; supports AWB, brand, reason, and payment-mode filters | Administrator |
| `GET /api/conversations` | Conversation summaries | Administrator |
| `POST /conversations` | Start a conversation for an NDR | Administrator + CSRF |
| `/conversations/{conversation_id}` | Conversation history and messages | Administrator |
| `POST /conversations/{conversation_id}/messages` | Add an operator/customer conversation message | Administrator + CSRF |
| `POST /api/conversations/{conversation_id}/takeover` | Assign a conversation to an operator | Administrator + CSRF |
| `POST /api/conversations/{conversation_id}/resume` | Resume automation | Administrator + CSRF |
| `POST /api/conversations/{conversation_id}/close` | Close a conversation | Administrator + CSRF |
| `/test-tms`, `/test-ingestion`, `/ingest-ndr` | TMS diagnostics and ingestion | Administrator |
| `/api/eval/*` | Evaluation conversation workflow | Evaluation bearer token |

FastAPI documentation routes are also protected. Request/response schemas for existing business endpoints are unchanged by the authentication layer.

## Tests

Run the complete suite from `backend`:

```powershell
python -m pytest -q
```

The suite includes authentication, CSRF, session expiry/tampering, logout, login throttling, evaluation-token separation, route protection, and conversation operator controls. Tests use an isolated temporary database and do not perform real TMS shipment writes. Test success does not by itself establish production readiness.

## Docker deployment

Build from the `backend` directory:

```powershell
docker build -t dellivery-ndr-rescue .
```

The image sets `APP_ENV=production` and fails closed without administrator authentication settings. Provide secrets at runtime, never during the image build. For a local Docker pilot, use HTTPS at the reverse proxy and persistent storage:

```powershell
docker volume create dellivery-ndr-data
docker run --detach --name dellivery-ndr-rescue `
  --publish 8000:8000 `
  --mount source=dellivery-ndr-data,target=/data `
  --env-file .env `
  --env APP_ENV=production `
  dellivery-ndr-rescue
```

The container defaults to `sqlite:////data/ndr_rescue.db`; mount `/data` on persistent storage. SQLite on an ephemeral filesystem loses data on restart or redeploy, and SQLite is not appropriate for multiple application instances. Database backup/restore and recovery procedures must be established before production use. No database migration is performed by this guide.

Check <http://localhost:8000/health>. The image has a container health check. A successful health check is not a security or end-to-end readiness verification.

## Vercel deployment

Vercel serverless instances cannot safely host the SQLite database or persistent authentication state. Provision a managed PostgreSQL database first; configure its connection string as `DATABASE_URL` in the Vercel project's runtime environment variables. The database must allow connections from the deployed function and the account must be permitted to create/update the application's schema during the one-time initialization.

Set the Vercel project Root Directory to `backend`. Configure these variables without committing them:

- `APP_ENV=production`
- `DATABASE_URL` — managed PostgreSQL connection URL; SQLite URLs are rejected on Vercel.
- `ADMIN_USERNAME`
- `ADMIN_PASSWORD_HASH` — generate a scrypt hash locally with `python -m app.auth_tools` from `backend`; enter the password only at the hidden prompt.
- `SESSION_SECRET` — at least 32 random bytes; changing it invalidates existing sessions.
- `EVALUATION_API_TOKEN` — required only when using evaluation endpoints.
- `TMS_BASE_URL` and `TMS_API_KEY` — required for TMS integration; use authorized credentials.

After configuring `DATABASE_URL`, initialize the schema once from a trusted environment with network access to that database and the same application version:

```powershell
python -m app.init_db
```

Do not run this against a database containing production data until its contents have been backed up and the schema change reviewed. `app.init_db` does not migrate SQLite records into PostgreSQL; transferring existing records requires a separately reviewed backup, mapping, and cutover procedure. The Vercel runtime intentionally skips automatic schema creation. Each function invocation connects to the shared PostgreSQL database, so sessions and login throttling persist across instances; PostgreSQL connectivity, backups, capacity, and recovery still need operational verification.

The deployment has not been verified until a real Vercel login, `/auth/session`, protected dashboard data request, and logout have all succeeded. For a login error, use its `X-Request-ID` to find the corresponding protected runtime traceback in Vercel logs; the response deliberately does not include internal exception details.

## TMS and production limitations

The TMS client is configured through `TMS_BASE_URL` and `TMS_API_KEY`. It retrieves NDR pages and implements request timeouts, retry handling for safe/idempotent requests, and idempotency keys for writes. Validate the integration against the actual authorized sandbox contract before relying on any shipment operation. Do not test writes against customer shipments.

Before public deployment, additionally validate:

- HTTPS termination and trusted proxy configuration.
- Secret provisioning and rotation, including `SESSION_SECRET` and `EVALUATION_API_TOKEN`.
- Persistent database operations, backups, and recovery.
- General API abuse/rate limiting and production monitoring/logging.
- The complete browser authentication and operator workflow.
- Actual TMS behavior using authorized sandbox-created shipments.
- Any messaging-provider integration; a production WhatsApp Business deployment is not included.

Changing `SESSION_SECRET` invalidates active sessions. Keep the evaluation bearer token in the external evaluation client's secret store. Multi-tenant operation, multiple operator accounts, role-based access, MFA, and verified production operations remain future work.

## Project information

- **Project:** Dellivery NDR Rescue
- **Category:** Logistics operations / failed-delivery recovery
- **Repository:** <https://github.com/Chavva-Harshita/delivery-rescue-fde>
- **Demo:** No verified public demo URL is currently provided.

**Every failed delivery deserves another chance.**
