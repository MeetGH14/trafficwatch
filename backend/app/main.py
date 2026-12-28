"""TrafficWatch API application entry point."""

import logging
import os
import time
from collections import defaultdict, deque

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.admin import router as admin_router
from app.api.dependencies import current_identity
from app.api.reports import router as reports_router
from app.database.connection import check_database_connection

logger = logging.getLogger("trafficwatch")
API = "/api/v1"
_write_windows: dict[str, deque[float]] = defaultdict(deque)

app = FastAPI(title="TrafficWatch API", description="Community traffic safety information for Mumbai.", version="1.0.0")
origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if origin.strip()]
if os.getenv("ENVIRONMENT", "development").lower() == "production":
    if not os.getenv("CORS_ORIGINS") or any("localhost" in origin or "127.0.0.1" in origin for origin in origins):
        raise RuntimeError("CORS_ORIGINS must contain only deployed frontend origins in production")
    if len(os.getenv("ADMIN_API_TOKEN", "")) < 32:
        raise RuntimeError("Set a random ADMIN_API_TOKEN of at least 32 characters in production")
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])
app.include_router(reports_router)
app.include_router(admin_router)


@app.middleware("http")
async def request_context(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        if origin and origin not in origins:
            return JSONResponse(status_code=403, content={"detail": "Origin is not allowed"})
        if request.url.path.startswith(API) and request.method in {"POST", "PATCH", "DELETE"}:
            client_ip = request.client.host if request.client else "unknown"
            now = time.monotonic()
            window = _write_windows[client_ip]
            while window and now - window[0] >= 60:
                window.popleft()
            if len(window) >= 60:
                return JSONResponse(status_code=429, content={"detail": "Too many changes in a short time. Please try again shortly."}, headers={"Retry-After": "60"})
            window.append(now)
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled API error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith(f"{API}/admin") else response.headers.get("Cache-Control", "no-cache")
    return response


@app.get("/", include_in_schema=False)
def root():
    return {"message": "TrafficWatch API", "docs": "/docs"}


@app.get(f"{API}/health")
def health():
    return {"status": "healthy", "application": "TrafficWatch"}


@app.get(f"{API}/health/database")
def database_health():
    try:
        check_database_connection()
        return {"status": "connected"}
    except Exception as exc:
        logger.warning("Database health check failed (%s)", type(exc).__name__)
        return JSONResponse(status_code=503, content={"status": "unavailable"})


@app.get(f"{API}/session")
def session(user=Depends(current_identity)):
    return {"id": str(user.id), "anonymous": True, "expires_at": user.expires_at.isoformat()}
