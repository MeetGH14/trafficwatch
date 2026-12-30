# TrafficWatch

TrafficWatch is an independent, anonymous-first community traffic safety service for Mumbai. Its primary workflow is reporting a police sighting on the live map as a delayed, generalized area report; it also supports community road reports and manually attributed public advisories. It is not a government service, emergency service, or official traffic guidance.

## Architecture

- **Frontend:** React 19, TypeScript, Vite, React Router, MapLibre GL JS, Vitest, Testing Library.
- **Map tiles:** Interactive MapLibre GL JS map using the OpenFreeMap Positron vector style, backed by OpenStreetMap data. Pan, zoom, clustered report markers, category colors, and map-based report placement are enabled. Set `VITE_MAP_STYLE_URL` to use another compatible MapLibre style. No map API key is required by the configured style.
- **API:** FastAPI, Pydantic, SQLAlchemy 2.x, psycopg, Alembic.
- **Database:** SQLite for local development; PostgreSQL for staging and production. Production refuses to start without `DATABASE_URL`.
- **Images:** JPEG, PNG, and WebP up to 4 MB. Images are decoded, metadata is removed, and the cleaned bytes are stored in PostgreSQL.
- **Official information:** The Mumbai Traffic Police website and public posts are useful attributed sources. No documented public traffic API was found during this implementation, so admins publish notices manually with a source URL. TrafficWatch does not scrape the site or represent posts as a live feed.

## Local setup

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Leave `DATABASE_URL` empty for the local SQLite default, or set it to a local Neon/PostgreSQL URL if you want to exercise PostgreSQL. If an existing `.env` contains a Neon URL that is unreachable from your network, explicitly set `DATABASE_URL=sqlite:///./trafficwatch.db` for local work. The app does not silently fall back from PostgreSQL to SQLite.

Run migrations and start the API:

```powershell
alembic upgrade head
uvicorn app.main:app --reload
```

The interactive OpenAPI page is `http://localhost:8000/docs`. Health endpoints are `/api/v1/health` and `/api/v1/health/database`.

### Frontend

```powershell
cd frontend
Copy-Item .env.example .env.local
npm ci
npm run dev
```

The Vite app runs at `http://localhost:5173`. Vite environment variables are bundled into the static site at build time.

## Environment variables

Backend variables are listed in [`backend/.env.example`](backend/.env.example). Production must set:

- `ENVIRONMENT=production` so session cookies have the `Secure` attribute.
- `DATABASE_URL` to the Neon PostgreSQL connection string (use the pooled connection URL and its required SSL parameters).
- `CORS_ORIGINS` to the exact deployed frontend origin or comma-separated trusted origins. Localhost values are rejected in production.
- `ADMIN_API_TOKEN` to a generated, private secret of at least 32 characters. For example: `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Do not commit the generated value.

Frontend variables are listed in [`frontend/.env.example`](frontend/.env.example): `VITE_API_URL` and `VITE_MAP_STYLE_URL`.

## Database and migrations

The migration history is in `backend/migrations/versions`. The initial revision creates anonymous users, report categories, reports, verifications, flags, media, official advisories, and moderation logs. A second revision stores image bytes in the database. IDs use UUIDs, active report lookups have indexes, flags and votes have uniqueness constraints, and report latitude/longitude has a composite index.

Useful commands (run from `backend`):

```powershell
alembic upgrade head
alembic current
alembic history
```

Run `alembic downgrade base` only against a disposable database; it removes the application tables.

## Main API routes

- `GET /api/v1/session`
- `GET /api/v1/reports`, `GET /api/v1/reports/nearby`, `GET /api/v1/reports/{id}`
- `POST /api/v1/reports`, `POST /api/v1/reports/{id}/media`
- `POST /api/v1/reports/{id}/verify`, `POST /api/v1/reports/{id}/flag`
- `GET /api/v1/me/contributions`
- `GET /api/v1/advisories`
- Protected administrator routes under `/api/v1/admin` for stats, report review, flags, anonymous identity suspension, advisory publishing/removal, and moderation history.

Every report is assigned a category expiry. Expired reports stop appearing publicly, are marked expired on report-list/stat requests, and their uploaded image bytes are removed at expiry. Community verification votes and flags are unique per anonymous identity and report. The current soft rate limits are a three-minute report cooldown per identity and an approximate two-hour nearby duplicate check.

## Safety and privacy

- Anonymous cookies are random, HttpOnly, SameSite Lax, Secure in production, expire after 90 days, and rotate every 30 days. Only SHA-256 token digests are stored.
- Clearing browser data or switching devices can lose access to an anonymous contribution history. No name, phone, email, or password is required.
- Public report locations are limited to the Mumbai region. Police-sighting reports are coarsened to about kilometre scale, hidden until an admin approves them, and remain delayed for at least one hour after submission. They expire after 12 hours. Descriptions and images are also held until moderation approval. This keeps the feature focused on delayed road-safety awareness rather than real-time officer tracking.
- Report images are limited by MIME, file signature, decoded format, pixel count, and size. EXIF and image metadata are removed before storage. Avoid uploading faces, number plates, or personal information.
- The API restricts CORS, rejects untrusted `Origin` headers for write requests, uses parameterized SQLAlchemy queries, validates request payloads, and requires an environment-configured administrator bearer token. Session cookies provide the public identity; no public login is required.
- Admin tokens are held in page memory only and are not saved in browser storage. Use HTTPS in production.

## Tests and production build

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
cd ..\frontend
npm test
npm run build
```

The backend test suite migrates a separate temporary SQLite database and exercises the HTTP API, including migration setup, anonymous session persistence, validation, duplicate reports, geographic filtering, voting, flags, expiry, image handling, contribution history, advisory publication, admin authorization, moderation, and enforcement-report delay. Frontend tests cover page navigation, report form flow, map location selection, API error display, contribution history, and admin authentication. MapLibre’s WebGL canvas is mocked in unit tests; its production module is built but needs browser/tile-network validation in the deployed environment.

## Render deployment preparation

[`render.yaml`](render.yaml) defines the FastAPI web service and Vite static site, including the SPA rewrite and health check. In the Render Blueprint flow, supply `DATABASE_URL` and `ADMIN_API_TOKEN` as private values. The API start command runs `alembic upgrade head` before Uvicorn, which avoids a paid pre-deploy command requirement. `CORS_ORIGINS` and frontend `VITE_API_URL` use the declared `trafficwatch-web` and `trafficwatch-api` service names.

The project has not been deployed. The configured Neon database was reachable during implementation: all three Alembic revisions were applied, the migration head and eight application tables were verified, the nine category seed rows were checked, and a transaction-only ORM probe wrote and rolled back rows across all models. `alembic check` reported no schema drift. The OpenFreeMap style URL and current official authority site are external services and can change independently. MapLibre’s browser canvas was unit-mocked, so check tile loading and mobile touch interactions in a real browser before inviting beta users.
