import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import database_session
from app.api.reports import expire_stale_reports, public_report
from app.database.models import AnonymousUser, ModerationLog, OfficialAdvisory, Report, ReportFlag
from app.schemas import AdvisoryCreate, FlagReviewCreate, ModerationCreate, SuspendCreate

router = APIRouter(prefix="/api/v1", tags=["advisories and administration"])


def admin_auth(authorization: str | None = Header(default=None)) -> str:
    expected = __import__("os").getenv("ADMIN_API_TOKEN", "")
    if len(expected) < 32:
        raise HTTPException(503, "Administrator access has not been configured")
    supplied = authorization.removeprefix("Bearer ") if authorization else ""
    if not supplied or not secrets.compare_digest(supplied, expected):
        raise HTTPException(401, "Administrator authentication required")
    return "environment-admin"


@router.get("/advisories")
def advisories(db: Session = Depends(database_session)):
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(OfficialAdvisory).where(OfficialAdvisory.source_url.is_not(None), OfficialAdvisory.published_at <= now, (OfficialAdvisory.expires_at.is_(None) | (OfficialAdvisory.expires_at > now))).order_by(OfficialAdvisory.published_at.desc()).limit(100)).all()
    return {"items": [{"id": str(r.id), "title": r.title, "description": r.description, "area": r.area, "source_url": r.source_url, "published_at": r.published_at.isoformat(), "expires_at": r.expires_at.isoformat() if r.expires_at else None, "source": "official"} for r in rows]}


@router.post("/admin/auth")
def admin_login(authorization: str | None = Header(default=None)):
    return {"authenticated": bool(admin_auth(authorization))}


@router.get("/admin/stats")
def admin_stats(_: str = Depends(admin_auth), db: Session = Depends(database_session)):
    expire_stale_reports(db)
    now = datetime.now(timezone.utc)
    category_counts = db.execute(select(Report.category, func.count(Report.id)).group_by(Report.category)).all()
    return {"total_reports": db.scalar(select(func.count(Report.id))) or 0, "pending": db.scalar(select(func.count(Report.id)).where(Report.status == "pending")) or 0, "verified": db.scalar(select(func.count(Report.id)).where(Report.status == "verified")) or 0, "disputed": db.scalar(select(func.count(Report.id)).where(Report.status == "disputed")) or 0, "rejected": db.scalar(select(func.count(Report.id)).where(Report.status == "rejected")) or 0, "expired": db.scalar(select(func.count(Report.id)).where(Report.expires_at <= now)) or 0, "flagged": db.scalar(select(func.count(func.distinct(ReportFlag.report_id))).where(ReportFlag.resolved_at.is_(None))) or 0, "categories": {key: count for key, count in category_counts}, "anonymous_contributors": db.scalar(select(func.count(AnonymousUser.id))) or 0, "active_advisories": db.scalar(select(func.count(OfficialAdvisory.id)).where((OfficialAdvisory.expires_at.is_(None)) | (OfficialAdvisory.expires_at > now))) or 0}


@router.get("/admin/reports")
def admin_reports(status: str | None = None, category: str | None = None, flagged_only: bool = False, limit: int = 100, _: str = Depends(admin_auth), db: Session = Depends(database_session)):
    query = select(Report).order_by(Report.created_at.desc()).limit(min(max(limit, 1), 300))
    if status: query = query.where(Report.status == status)
    if category: query = query.where(Report.category == category)
    if flagged_only: query = query.where(Report.flags_count > 0)
    return {"items": [public_report(row) | {"user_id": str(row.user_id)} for row in db.scalars(query)]}


@router.get("/admin/flags")
def admin_flags(resolved: bool = False, _: str = Depends(admin_auth), db: Session = Depends(database_session)):
    query = select(ReportFlag, Report).join(Report, Report.id == ReportFlag.report_id).order_by(ReportFlag.created_at.desc()).limit(200)
    query = query.where(ReportFlag.resolved_at.is_not(None) if resolved else ReportFlag.resolved_at.is_(None))
    return {"items": [{"id": str(flag.id), "report": public_report(report), "reason": flag.reason, "details": flag.details, "created_at": flag.created_at.isoformat(), "resolved_at": flag.resolved_at.isoformat() if flag.resolved_at else None, "resolution": flag.resolution} for flag, report in db.execute(query)]}


@router.patch("/admin/flags/{flag_id}")
def review_flag(flag_id: uuid.UUID, payload: FlagReviewCreate, _: str = Depends(admin_auth), db: Session = Depends(database_session)):
    flag = db.get(ReportFlag, flag_id)
    if not flag: raise HTTPException(404, "Flag not found")
    if flag.resolved_at is not None: raise HTTPException(409, "This flag has already been reviewed")
    report = db.get(Report, flag.report_id)
    flag.resolved_at = datetime.now(timezone.utc)
    flag.resolution = payload.action
    if payload.action == "remove": report.status = "removed"
    elif report.status == "pending": report.status = "verified"
    db.add(ModerationLog(report_id=report.id, action=f"flag_{payload.action}", admin_actor="environment-admin", note=payload.note))
    db.commit()
    return {"status": "resolved", "action": payload.action}


@router.get("/admin/users")
def admin_users(limit: int = 100, _: str = Depends(admin_auth), db: Session = Depends(database_session)):
    users = db.scalars(select(AnonymousUser).order_by(AnonymousUser.created_at.desc()).limit(min(max(limit, 1), 300))).all()
    return {"items": [{"id": str(user.id), "created_at": user.created_at.isoformat(), "suspended": user.suspended_at is not None, "reports": db.scalar(select(func.count(Report.id)).where(Report.user_id == user.id)) or 0} for user in users]}


@router.patch("/admin/reports/{report_id}")
def moderate_report(report_id: uuid.UUID, payload: ModerationCreate, _: str = Depends(admin_auth), db: Session = Depends(database_session)):
    row = db.get(Report, report_id)
    if not row: raise HTTPException(404, "Report not found")
    row.status = {"approve": "verified", "reject": "rejected", "remove": "removed"}[payload.action]
    db.add(ModerationLog(report_id=row.id, action=payload.action, admin_actor="environment-admin", note=payload.note))
    db.commit()
    return public_report(row)


@router.post("/admin/users/{user_id}/suspend")
def suspend_user(user_id: uuid.UUID, payload: SuspendCreate, _: str = Depends(admin_auth), db: Session = Depends(database_session)):
    user = db.get(AnonymousUser, user_id)
    if not user: raise HTTPException(404, "Anonymous identity not found")
    user.suspended_at = datetime.now(timezone.utc)
    db.add(ModerationLog(target_user_id=user.id, action="suspend", admin_actor="environment-admin", note=payload.note))
    db.commit()
    return {"status": "suspended"}


@router.post("/admin/advisories", status_code=201)
def create_advisory(payload: AdvisoryCreate, _: str = Depends(admin_auth), db: Session = Depends(database_session)):
    if payload.expires_at and payload.expires_at <= payload.published_at: raise HTTPException(422, "Expiry must be after publication")
    row = OfficialAdvisory(title=payload.title, description=payload.description, area=payload.area, source_url=str(payload.source_url), published_at=payload.published_at, expires_at=payload.expires_at)
    db.add(row)
    db.add(ModerationLog(action="publish_advisory", admin_actor="environment-admin", note=payload.title))
    db.commit()
    db.refresh(row)
    return {"id": str(row.id), "title": row.title, "description": row.description, "area": row.area, "source_url": row.source_url, "published_at": row.published_at.isoformat(), "expires_at": row.expires_at.isoformat() if row.expires_at else None}


@router.get("/admin/advisories")
def admin_advisories(_: str = Depends(admin_auth), db: Session = Depends(database_session)):
    rows = db.scalars(select(OfficialAdvisory).order_by(OfficialAdvisory.published_at.desc()).limit(200))
    return {"items": [{"id": str(row.id), "title": row.title, "description": row.description, "area": row.area, "source_url": row.source_url, "published_at": row.published_at.isoformat(), "expires_at": row.expires_at.isoformat() if row.expires_at else None} for row in rows]}


@router.delete("/admin/advisories/{advisory_id}", status_code=204)
def delete_advisory(advisory_id: uuid.UUID, _: str = Depends(admin_auth), db: Session = Depends(database_session)):
    row = db.get(OfficialAdvisory, advisory_id)
    if not row: raise HTTPException(404, "Advisory not found")
    db.add(ModerationLog(action="remove_advisory", admin_actor="environment-admin", note=row.title))
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.get("/admin/moderation")
def moderation_history(_: str = Depends(admin_auth), db: Session = Depends(database_session)):
    rows = db.scalars(select(ModerationLog).order_by(ModerationLog.created_at.desc()).limit(300))
    return {"items": [{"id": str(row.id), "report_id": str(row.report_id) if row.report_id else None, "target_user_id": str(row.target_user_id) if row.target_user_id else None, "action": row.action, "admin_actor": row.admin_actor, "note": row.note, "created_at": row.created_at.isoformat()} for row in rows]}

