import math
import io
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import Response as BinaryResponse
from PIL import Image, UnidentifiedImageError
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import current_identity, database_session, get_or_create_identity
from app.database.models import AnonymousUser, Report, ReportCategory, ReportFlag, ReportMedia, ReportVerification
from app.schemas import FlagCreate, ReportCreate, VoteCreate

router = APIRouter(prefix="/api/v1", tags=["community reports"])
MUMBAI_MIN_LAT, MUMBAI_MAX_LAT = 18.8, 19.5
MUMBAI_MIN_LON, MUMBAI_MAX_LON = 72.7, 73.2


def public_report(row: Report) -> dict:
    lat, lon = row.latitude, row.longitude
    if row.category == "enforcement_awareness":
        lat, lon = round(lat, 2), round(lon, 2)
    return {"id": str(row.id), "category": row.category, "description": row.description, "latitude": lat, "longitude": lon, "status": row.status, "source": row.source, "confirms": row.confirms, "disputes": row.disputes, "flags_count": row.flags_count, "created_at": row.created_at.isoformat(), "expires_at": row.expires_at.isoformat(), "media": [f"/api/v1/media/{m.id}" for m in getattr(row, "media", [])]}


def is_expired(row: Report) -> bool:
    expires = row.expires_at.replace(tzinfo=timezone.utc) if row.expires_at.tzinfo is None else row.expires_at
    return expires <= datetime.now(timezone.utc)


def enforcement_visible(row: Report) -> bool:
    created = row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at
    return row.status == "verified" and created <= datetime.now(timezone.utc) - timedelta(hours=1)


def expire_stale_reports(db: Session) -> None:
    now = datetime.now(timezone.utc)
    expired_ids = select(Report.id).where(Report.expires_at <= now, Report.status != "expired")
    db.execute(delete(ReportMedia).where(ReportMedia.report_id.in_(expired_ids)))
    db.query(Report).filter(Report.expires_at <= now, Report.status != "expired").update({"status": "expired", "updated_at": now}, synchronize_session=False)
    db.commit()


@router.get("/reports")
def list_reports(category: str | None = None, status: str | None = None, limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0), db: Session = Depends(database_session)):
    expire_stale_reports(db)
    now = datetime.now(timezone.utc)
    query = select(Report).where(Report.status.notin_(["expired", "rejected", "removed"]), or_(Report.category != "enforcement_awareness", and_(Report.status == "verified", Report.created_at <= now - timedelta(hours=1)))).order_by(Report.created_at.desc())
    if category: query = query.where(Report.category == category)
    if status: query = query.where(Report.status == status)
    rows = db.scalars(query.limit(limit).offset(offset)).all()
    return {"items": [public_report(row) for row in rows], "limit": limit, "offset": offset}


@router.get("/reports/nearby")
def nearby_reports(latitude: float = Query(19.076, ge=MUMBAI_MIN_LAT, le=MUMBAI_MAX_LAT), longitude: float = Query(72.878, ge=MUMBAI_MIN_LON, le=MUMBAI_MAX_LON), radius_km: float = Query(10, gt=0, le=50), category: str | None = None, db: Session = Depends(database_session)):
    expire_stale_reports(db)
    lat_delta = radius_km / 110.574
    lon_delta = radius_km / max(10, 111.320 * math.cos(math.radians(latitude)))
    now = datetime.now(timezone.utc)
    query = select(Report).where(Report.status.notin_(["expired", "rejected", "removed"]), Report.expires_at > now, or_(Report.category != "enforcement_awareness", and_(Report.status == "verified", Report.created_at <= now - timedelta(hours=1))), Report.latitude.between(latitude - lat_delta, latitude + lat_delta), Report.longitude.between(longitude - lon_delta, longitude + lon_delta))
    if category: query = query.where(Report.category == category)
    rows = db.scalars(query.order_by(Report.created_at.desc()).limit(250)).all()
    found = []
    for row in rows:
        dlat, dlon = math.radians(row.latitude - latitude), math.radians(row.longitude - longitude)
        a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(latitude)) * math.cos(math.radians(row.latitude)) * math.sin(dlon / 2) ** 2
        distance = 6371 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        if distance <= radius_km:
            found.append({**public_report(row), "distance_km": round(distance, 2)})
    return {"items": found, "center": {"latitude": latitude, "longitude": longitude}, "radius_km": radius_km}


@router.get("/reports/{report_id}")
def report_detail(report_id: uuid.UUID, db: Session = Depends(database_session)):
    row = db.get(Report, report_id)
    if not row or row.status in {"rejected", "removed"}: raise HTTPException(404, "Report not found")
    if row.category == "enforcement_awareness" and not enforcement_visible(row):
        raise HTTPException(404, "Report not found")
    if is_expired(row): raise HTTPException(410, "This report has expired")
    return public_report(row)


@router.post("/reports", status_code=201)
def create_report(payload: ReportCreate, request: Request, response: Response, user: AnonymousUser = Depends(current_identity), db: Session = Depends(database_session)):
    category = db.get(ReportCategory, payload.category)
    if category is None: raise HTTPException(422, "Unsupported report category")
    now = datetime.now(timezone.utc)
    recent = db.scalar(select(Report).where(Report.user_id == user.id, Report.created_at > now - timedelta(minutes=3)))
    if recent: raise HTTPException(429, "Please wait before submitting another report")
    near_duplicate = db.scalar(select(Report).where(Report.category == payload.category, Report.expires_at > now, func.abs(Report.latitude - payload.latitude) < 0.002, func.abs(Report.longitude - payload.longitude) < 0.002, Report.created_at > now - timedelta(hours=2)))
    if near_duplicate: raise HTTPException(409, "A similar active report already exists nearby")
    row = Report(user_id=user.id, category=payload.category, description=payload.description.strip(), latitude=payload.latitude, longitude=payload.longitude, status="pending", source="community", expires_at=now + timedelta(hours=category.expiry_hours))
    db.add(row)
    db.commit()
    db.refresh(row)
    return public_report(row)


@router.post("/reports/{report_id}/verify")
def verify_report(report_id: uuid.UUID, payload: VoteCreate, user: AnonymousUser = Depends(current_identity), db: Session = Depends(database_session)):
    row = db.get(Report, report_id)
    if not row or row.status in {"rejected", "removed"}: raise HTTPException(404, "Report not found")
    if row.category == "enforcement_awareness" and not enforcement_visible(row): raise HTTPException(404, "Report not found")
    if is_expired(row): raise HTTPException(410, "This report has expired")
    if row.user_id == user.id: raise HTTPException(403, "You cannot verify your own report")
    db.add(ReportVerification(report_id=report_id, user_id=user.id, vote=payload.vote))
    if payload.vote == "confirm": row.confirms += 1
    else: row.disputes += 1
    if row.confirms >= 3: row.status = "verified"
    elif row.disputes >= 2: row.status = "disputed"
    try: db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "You have already verified this report") from exc
    return public_report(row)


@router.post("/reports/{report_id}/flag", status_code=201)
def flag_report(report_id: uuid.UUID, payload: FlagCreate, user: AnonymousUser = Depends(current_identity), db: Session = Depends(database_session)):
    row = db.get(Report, report_id)
    if not row or row.status in {"rejected", "removed"}: raise HTTPException(404, "Report not found")
    if row.category == "enforcement_awareness" and not enforcement_visible(row): raise HTTPException(404, "Report not found")
    if is_expired(row): raise HTTPException(410, "This report has expired")
    if row.user_id == user.id: raise HTTPException(403, "You cannot flag your own report")
    db.add(ReportFlag(report_id=report_id, user_id=user.id, reason=payload.reason, details=payload.details))
    row.flags_count += 1
    try: db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "You have already flagged this report") from exc
    return {"status": "received", "flag_count": row.flags_count}


@router.post("/reports/{report_id}/media", status_code=201)
async def upload_report_media(report_id: uuid.UUID, file: UploadFile = File(...), user: AnonymousUser = Depends(current_identity), db: Session = Depends(database_session)):
    row = db.get(Report, report_id)
    if not row: raise HTTPException(404, "Report not found")
    if row.user_id != user.id: raise HTTPException(403, "Only the report author can add a photograph")
    if file.content_type not in {"image/jpeg", "image/png", "image/webp"}: raise HTTPException(415, "Upload a JPEG, PNG, or WebP image")
    if db.scalar(select(func.count(ReportMedia.id)).where(ReportMedia.report_id == report_id)) >= 3: raise HTTPException(400, "A report can include at most three images")
    data = await file.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024: raise HTTPException(413, "Image must be 4 MB or smaller")
    signatures = {"image/jpeg": data.startswith(b"\xff\xd8\xff"), "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"), "image/webp": len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"}
    if not signatures[file.content_type]: raise HTTPException(415, "The file contents do not match the selected image type")
    format_name = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}[file.content_type]
    try:
        image = Image.open(io.BytesIO(data))
        if image.format != format_name: raise HTTPException(415, "The image file format is invalid")
        if image.width * image.height > 20_000_000: raise HTTPException(413, "Image dimensions exceed 20 megapixels")
        image.load()
        if format_name == "JPEG" and image.mode not in {"RGB", "L"}: image = image.convert("RGB")
        cleaned = io.BytesIO()
        image.save(cleaned, format=format_name, exif=b"")
        data = cleaned.getvalue()
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(415, "The uploaded file is not a readable image") from exc
    if len(data) > 4 * 1024 * 1024: raise HTTPException(413, "Processed image must be 4 MB or smaller")
    media_id = uuid.uuid4()
    media = ReportMedia(id=media_id, report_id=report_id, storage_key=str(media_id), content_type=file.content_type, size_bytes=len(data), data=data)
    db.add(media)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"id": str(media.id), "url": f"/api/v1/media/{media.id}", "content_type": media.content_type}


@router.get("/media/{media_id}")
def get_report_media(media_id: uuid.UUID, db: Session = Depends(database_session)):
    media = db.get(ReportMedia, media_id)
    if not media: raise HTTPException(404, "Image not found")
    report = db.get(Report, media.report_id)
    if report.status in {"expired", "rejected", "removed"} or is_expired(report): raise HTTPException(404, "Image not found")
    if report.category == "enforcement_awareness" and not enforcement_visible(report): raise HTTPException(404, "Image not found")
    return BinaryResponse(content=media.data, media_type=media.content_type, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=3600", "Content-Disposition": "inline"})


@router.get("/me/contributions")
def contributions(request: Request, response: Response, user: AnonymousUser = Depends(current_identity), db: Session = Depends(database_session)):
    expire_stale_reports(db)
    reports = db.scalars(select(Report).where(Report.user_id == user.id).order_by(Report.created_at.desc()).limit(100)).all()
    votes = db.scalars(select(ReportVerification).where(ReportVerification.user_id == user.id).order_by(ReportVerification.created_at.desc()).limit(100)).all()
    return {"reports": [public_report(row) for row in reports], "verifications": [{"report_id": str(v.report_id), "vote": v.vote, "created_at": v.created_at.isoformat()} for v in votes], "stats": {"reports": len(reports), "verifications": len(votes)}}

