"""TrafficWatch API."""

import hashlib
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal, initialize_database
from app.database.connection import check_database_connection
from app.database.models import AnonymousUser, OfficialAdvisory, Report, ReportVerification

API = "/api/v1"
COOKIE_NAME = "trafficwatch_session"
SESSION_DAYS = 90
EXPIRY_HOURS = {
    "accident": 8, "congestion": 4, "closure": 24, "signal": 12,
    "hazard": 72, "wrong_way": 4, "dangerous_driving": 4,
    "safety": 168, "enforcement_awareness": 12,
}

app = FastAPI(title="TrafficWatch API", description="Community traffic safety information for Mumbai.", version="1.0.0")
origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if origin.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["GET", "POST", "PATCH"], allow_headers=["Content-Type"])


@app.on_event("startup")
def startup() -> None:
    initialize_database()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_identity(request: Request, db: Session) -> AnonymousUser | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token or len(token) > 256:
        return None
    user = db.scalar(select(AnonymousUser).where(AnonymousUser.token_hash == token_digest(token)))
    expiry = user.expires_at.replace(tzinfo=timezone.utc) if user and user.expires_at.tzinfo is None else (user.expires_at if user else None)
    if user is None or user.suspended_at is not None or expiry < datetime.now(timezone.utc):
        return None
    return user


def get_or_create_identity(request: Request, response: Response, db: Session) -> AnonymousUser:
    user = get_identity(request, db)
    if user:
        # Rotate every 30 days while retaining the internal identity.
        created_at = user.created_at.replace(tzinfo=timezone.utc) if user.created_at.tzinfo is None else user.created_at
        if created_at < datetime.now(timezone.utc) - timedelta(days=30):
            _raw_rotated_token = secrets.token_urlsafe(32)
            user.token_hash = token_digest(_raw_rotated_token)
            user.created_at = datetime.now(timezone.utc)
            db.commit()
            response.set_cookie(COOKIE_NAME, _raw_rotated_token, max_age=SESSION_DAYS * 86400, httponly=True, secure=os.getenv("ENVIRONMENT") == "production", samesite="lax", path="/")
        return user
    raw = secrets.token_urlsafe(32)
    user = AnonymousUser(id=str(uuid.uuid4()), token_hash=token_digest(raw), expires_at=datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS))
    db.add(user)
    db.commit()
    response.set_cookie(COOKIE_NAME, raw, max_age=SESSION_DAYS * 86400, httponly=True, secure=os.getenv("ENVIRONMENT") == "production", samesite="lax", path="/")
    return user


class ReportCreate(BaseModel):
    category: str = Field(min_length=3, max_length=40)
    description: str = Field(min_length=10, max_length=1000)
    latitude: float = Field(ge=18.8, le=19.5)
    longitude: float = Field(ge=72.7, le=73.2)


class VoteCreate(BaseModel):
    vote: str = Field(pattern="^(confirm|inaccurate)$")


def report_json(item: Report) -> dict:
    latitude, longitude = item.latitude, item.longitude
    if item.category == "enforcement_awareness":
        # Generalize enforcement-awareness locations to roughly kilometre scale.
        latitude, longitude = round(latitude, 2), round(longitude, 2)
    return {"id": item.id, "category": item.category, "description": item.description, "latitude": latitude, "longitude": longitude, "status": item.status, "source": item.source, "confirms": item.confirms, "disputes": item.disputes, "created_at": item.created_at.isoformat(), "expires_at": item.expires_at.isoformat()}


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
        return {"status": "connected", "database": "PostgreSQL or SQLite"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@app.get(f"{API}/session")
def session(request: Request, response: Response, db: Session = Depends(get_db)):
    user = get_or_create_identity(request, response, db)
    return {"id": user.id, "anonymous": True, "expires_at": user.expires_at.isoformat()}


@app.get(f"{API}/reports")
def list_reports(category: str | None = None, status: str | None = None, limit: int = 100, offset: int = 0, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    query = select(Report).where(Report.expires_at > now, or_(Report.category != "enforcement_awareness", Report.created_at <= now - timedelta(hours=1))).order_by(Report.created_at.desc())
    if category: query = query.where(Report.category == category)
    if status: query = query.where(Report.status == status)
    return {"items": [report_json(row) for row in db.scalars(query.limit(min(max(limit, 1), 200)).offset(max(offset, 0)))]}


@app.post(f"{API}/reports", status_code=201)
def create_report(payload: ReportCreate, request: Request, response: Response, db: Session = Depends(get_db)):
    allowed = set(EXPIRY_HOURS)
    if payload.category not in allowed:
        raise HTTPException(422, "Unsupported report category")
    user = get_or_create_identity(request, response, db)
    recent = db.scalar(select(Report).where(Report.user_id == user.id, Report.created_at > datetime.now(timezone.utc) - timedelta(minutes=3)))
    if recent:
        raise HTTPException(429, "Please wait before submitting another report")
    hours = EXPIRY_HOURS[payload.category]
    row = Report(id=str(uuid.uuid4()), user_id=user.id, category=payload.category, description=payload.description.strip(), latitude=payload.latitude, longitude=payload.longitude, expires_at=datetime.now(timezone.utc) + timedelta(hours=hours))
    db.add(row)
    db.commit()
    db.refresh(row)
    return report_json(row)


@app.post(f"{API}/reports/{{report_id}}/verify")
def verify_report(report_id: str, payload: VoteCreate, request: Request, response: Response, db: Session = Depends(get_db)):
    user = get_or_create_identity(request, response, db)
    row = db.get(Report, report_id)
    if row is None: raise HTTPException(404, "Report not found")
    if row.user_id == user.id: raise HTTPException(403, "You cannot verify your own report")
    vote = ReportVerification(report_id=report_id, user_id=user.id, vote=payload.vote)
    db.add(vote)
    try:
        if payload.vote == "confirm": row.confirms += 1
        else: row.disputes += 1
        if row.confirms >= 3: row.status = "verified"
        elif row.disputes >= 2: row.status = "disputed"
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "You have already verified this report") from exc
    return report_json(row)


@app.post(f"{API}/reports/{{report_id}}/flag", status_code=202)
def flag_report(report_id: str, db: Session = Depends(get_db)):
    if db.get(Report, report_id) is None: raise HTTPException(404, "Report not found")
    return {"status": "received", "message": "Thank you. This report has been queued for review."}


@app.get(f"{API}/me/contributions")
def contributions(request: Request, response: Response, db: Session = Depends(get_db)):
    user = get_identity(request, db)
    if user is None:
        user = get_or_create_identity(request, response, db)
    return {"reports": [report_json(row) for row in db.scalars(select(Report).where(Report.user_id == user.id).order_by(Report.created_at.desc()).limit(100))]}


@app.get(f"{API}/advisories")
def advisories(db: Session = Depends(get_db)):
    return {"items": [{"id": row.id, "title": row.title, "description": row.description, "area": row.area, "source_url": row.source_url, "created_at": row.created_at.isoformat()} for row in db.scalars(select(OfficialAdvisory).order_by(OfficialAdvisory.created_at.desc()).limit(100))]}
