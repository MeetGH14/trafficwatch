# TrafficWatch

TrafficWatch is an independent, community-powered traffic safety MVP for Mumbai. It is not a government service. Reports can be incomplete or inaccurate; use official channels for emergencies and obey traffic rules.

## Run locally

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Without `DATABASE_URL`, the API uses a local SQLite file (`backend/trafficwatch.db`) so a fresh checkout can run. For Neon, set `DATABASE_URL` in `backend/.env` or the service environment to the PostgreSQL connection string. The API automatically creates the current MVP tables at startup. API docs are at `http://localhost:8000/docs`.

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Set `VITE_API_URL` to the API base URL including `/api/v1` when the API is not at `http://localhost:8000`. The local Vite origin is allowed by default. Set comma-separated `CORS_ORIGINS` in production. Set `ENVIRONMENT=production` so anonymous cookies use `Secure` over HTTPS.

## Current API

- `GET /api/v1/health` and `GET /api/v1/health/database`
- `GET /api/v1/session`
- `GET /api/v1/reports?category=&status=&limit=&offset=`
- `POST /api/v1/reports`
- `POST /api/v1/reports/{id}/verify` with `{"vote":"confirm"}` or `{"vote":"inaccurate"}`
- `POST /api/v1/reports/{id}/flag`
- `GET /api/v1/me/contributions`
- `GET /api/v1/advisories`

Anonymous identities use random HttpOnly cookie tokens; only SHA-256 token digests are stored. Clearing browser data can remove an identity. Community report lifetimes vary by category. Enforcement-awareness reports are delayed/generalized in the interface and should never include precise police positions.

## Deploying on Render

Create a Render web service from this repository with root directory `backend`, build command `pip install -r requirements.txt`, and start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Set `DATABASE_URL`, `CORS_ORIGINS` (the deployed frontend origin), and `ENVIRONMENT=production`. Use the API health path `/api/v1/health` for the health check.

Create a Render static site with root directory `frontend`, build command `npm ci && npm run build`, and publish directory `dist`. Set `VITE_API_URL` to the deployed API URL plus `/api/v1`. No deploy or public release is performed from this repository.

## Development checks

```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
cd ..\frontend
npm run build
```

## MVP limits

The current map is an illustrative, schematic Mumbai basemap with real API report markers; it is not a MapLibre navigable map. No official traffic API is configured, and the advisories endpoint is currently read-only. Admin authentication and moderation workflows, media uploads, durable flag records, Alembic migrations, rate limiting beyond a basic report cooldown, and browser-based component tests remain to be implemented before production use. The MVP does not display fabricated incident reports.
