# Dellivery NDR Rescue

FastAPI backend and operations dashboard for NDR recovery.

## Local run

From this directory, create a virtual environment and install `requirements.txt`. Configure authentication and TMS credentials in the untracked `.env` file. Generate the password hash and random secrets rather than saving plaintext passwords:

```powershell
.\venv\Scripts\python.exe -m app.auth_tools
.\venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Use the first command's output for `ADMIN_PASSWORD_HASH`, and generate separate values for `SESSION_SECRET` and `EVALUATION_API_TOKEN`. The `.env` file should contain:

```text
APP_ENV=development
ADMIN_USERNAME=your-operator-name
ADMIN_PASSWORD_HASH=<scrypt hash from the password tool>
SESSION_SECRET=<random secret, at least 32 bytes>
EVALUATION_API_TOKEN=<separate random token, at least 32 bytes>
TMS_BASE_URL=<authorized TMS endpoint>
TMS_API_KEY=<authorized TMS credential>
```

Then run:

```powershell
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The local database defaults to `./ndr_rescue.db`. Set `DATABASE_URL` to override it.

## Authentication and access

All dashboard and operational routes require an administrator session, including the API, conversation history and operator actions, ingestion/TMS diagnostics, FastAPI documentation, and the dashboard HTML asset. The login form is at `/login`. Sessions are signed and checked against revocable database records, expire after eight hours, use `HttpOnly` and `SameSite=Lax` cookies, and set `Secure` whenever `APP_ENV` is not `development`. Five failed logins within 15 minutes trigger a 15-minute lockout scoped to the configured account and client address. Browser state-changing requests require both a same-origin check and a CSRF token.

Only `/health`, `/login`, `/auth/login`, and non-sensitive local static assets are public. `/health` is intentionally public for platform health checks; unauthenticated requests to `/` are redirected to login. The evaluation routes under `/api/eval/*` use a separate `Authorization: Bearer <EVALUATION_API_TOKEN>` credential and do not accept administrator cookies as a substitute. Keep that token in the evaluation client's secret store; it is never sent to dashboard JavaScript.

The app refuses production startup when `APP_ENV=production` and the administrator username, valid scrypt password hash, or 32-byte session secret is missing/invalid. Evaluation routes return `503` unless a separate token of at least 32 bytes is configured. Do not expose the service without HTTPS and a persistent database volume. For a production deployment, set `APP_ENV=production`, supply all secrets through the platform's secret manager, and configure the external evaluation client with its bearer token.

## Docker

Build the image from this directory:

```sh
docker build -t dellivery-ndr-rescue .
```

The image runs with `APP_ENV=production`; it will fail closed at startup unless `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH`, and `SESSION_SECRET` are supplied. Supply those values, the separate evaluation token, and TMS credentials through a runtime secret store or an untracked env file. Never bake secrets into the image. Use HTTPS at the reverse proxy and mount a persistent Docker volume at `/data`:

```sh
docker volume create dellivery-ndr-data
docker run --detach --name dellivery-ndr-rescue \
  --publish 8000:8000 \
  --mount source=dellivery-ndr-data,target=/data \
  --env-file .env \
  --env APP_ENV=production \
  dellivery-ndr-rescue
```

The container defaults `DATABASE_URL` to `sqlite:////data/ndr_rescue.db`. Keep `/data` on persistent storage. SQLite can support a small, single-instance pilot with a persistent disk, but not ephemeral storage or multiple app instances. The current schema bootstrap is SQLite-oriented; PostgreSQL requires a reviewed migration and integration validation before switching. No database migration is performed by this guide.

Check `http://localhost:8000/health`. The image includes a container health check.

This implementation has one configured administrator identity and does not provide user provisioning, roles, MFA, or per-operator audit identity. Login throttling is scoped to the configured account and the connecting client address; configure the proxy so source addresses are trustworthy, and consider an upstream WAF/rate limiter for internet-facing use. Rotate the session and evaluation secrets through the deployment secret manager; changing `SESSION_SECRET` invalidates all active sessions.

The sandbox TMS contract is documented at <https://d2fx6o52qv8n2b.cloudfront.net>. Configure only sandbox credentials for testing. Do not exercise TMS write operations against customer shipments.

## Endpoints

- `GET /health` — process health
- `GET /login`, `POST /auth/login`, `GET /auth/session`, `POST /auth/logout` — administrator sign-in/session
- `GET /dashboard` — authenticated operations dashboard
- `GET /api/overview`, `/api/ndr`, `/api/conversations` — authenticated dashboard data
- `POST /api/conversations/{conversation_id}/takeover|resume|close` — authenticated, CSRF-protected conversation operations
- `/test-tms`, `/test-ingestion`, `/ingest-ndr`, and `/conversations/*` — authenticated operational routes
- `/api/eval/*` — separate bearer-token authenticated evaluation routes
