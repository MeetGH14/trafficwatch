import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.database.models import AnonymousUser

COOKIE_NAME = "trafficwatch_session"
SESSION_DAYS = 90


def database_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def identity_from_request(request: Request, db: Session) -> AnonymousUser | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token or len(token) > 256:
        return None
    user = db.query(AnonymousUser).filter(AnonymousUser.token_hash == token_digest(token)).one_or_none()
    if user is None:
        return None
    if user.suspended_at is not None:
        raise HTTPException(403, "This anonymous identity has been suspended")
    expires = user.expires_at.replace(tzinfo=timezone.utc) if user.expires_at.tzinfo is None else user.expires_at
    if expires <= datetime.now(timezone.utc):
        return None
    return user


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_DAYS * 86400, expires=SESSION_DAYS * 86400, httponly=True, secure=os.getenv("ENVIRONMENT", "development").lower() == "production", samesite="lax", path="/")


def get_or_create_identity(request: Request, response: Response, db: Session) -> AnonymousUser:
    user = identity_from_request(request, db)
    now = datetime.now(timezone.utc)
    if user:
        rotated = user.token_rotated_at.replace(tzinfo=timezone.utc) if user.token_rotated_at.tzinfo is None else user.token_rotated_at
        if rotated < now - timedelta(days=30):
            raw = secrets.token_urlsafe(32)
            user.token_hash = token_digest(raw)
            user.token_rotated_at = now
            user.expires_at = now + timedelta(days=SESSION_DAYS)
            db.commit()
            set_session_cookie(response, raw)
        return user
    raw = secrets.token_urlsafe(32)
    user = AnonymousUser(token_hash=token_digest(raw), expires_at=now + timedelta(days=SESSION_DAYS), token_rotated_at=now)
    db.add(user)
    db.commit()
    db.refresh(user)
    set_session_cookie(response, raw)
    return user


def current_identity(request: Request, response: Response, db: Session = Depends(database_session)) -> AnonymousUser:
    return get_or_create_identity(request, response, db)

