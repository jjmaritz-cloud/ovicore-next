"""Stage 7A: company-scoped mandatory approval positions (configuration only)."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, ForeignKey, Integer, String, JSON, UniqueConstraint
from sqlalchemy.orm import Session
from app import models
from app.db import Base, get_db
from app.routers.auth import get_current_user

router = APIRouter(prefix="/api/bmp-approval", tags=["BMP approval configuration"])
MODULES = {"Broilers": "enable_broilers", "Commercial Rearing": "enable_layers",
           "Commercial Layers": "enable_layers", "Breeder Rearing": "enable_breeders",
           "Breeder Production": "enable_breeders"}
Production = Literal["Broilers", "Commercial Rearing", "Commercial Layers", "Breeder Rearing", "Breeder Production"]


class BMPApprovalPosition(Base):
    __tablename__ = "bmp_approval_positions"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    production_type = Column(String(50), nullable=False)
    level = Column(Integer, nullable=False)
    user_id = Column(Integer, ForeignKey("app_users.id", ondelete="SET NULL"), nullable=True)
    last_name = Column(String(255), nullable=False)
    history = Column(JSON, nullable=False, default=list)
    __table_args__ = (UniqueConstraint("company_id", "production_type", "user_id", name="uq_bmp_approval_position_user"),)


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    level: int = Field(default=1, ge=1, le=10, strict=True)
    production_type: Production


class Replacement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=500)


def company_scope(db, actor, company_id, lock=False):
    if not actor.active or not (actor.is_global_admin or (actor.is_company_admin and actor.company_id == company_id)):
        raise HTTPException(403, "Company administrator access required")
    q = db.query(models.Company).filter(models.Company.id == company_id, models.Company.active.is_(True))
    company = (q.with_for_update() if lock else q).first()
    if not company:
        raise HTTPException(404, "Active company not found")
    return company


def eligible(user, company_id):
    return bool(user and user.company_id == company_id and user.active and not user.is_global_admin)


def positions(db, company_id):
    return db.query(BMPApprovalPosition).filter_by(company_id=company_id).order_by(BMPApprovalPosition.level, BMPApprovalPosition.id).all()


def snapshot(db, company):
    users = {u.id: u for u in db.query(models.AppUser).filter_by(company_id=company.id).all()}
    result = []
    for module, flag in MODULES.items():
        if not getattr(company, flag):
            continue
        rows = []
        for p in positions(db, company.id):
            if p.production_type != module:
                continue
            u = users.get(p.user_id)
            status = "Active" if eligible(u, company.id) else "Inactive" if u else "Vacant"
            rows.append(dict(id=p.id, level=p.level, user_id=u.id if u else None,
                             name=u.full_name if u else p.last_name, status=status))
        result.append(dict(production_type=module, valid=bool(rows) and all(r['status']=='Active' for r in rows), positions=rows))
    return result


def record(p, actor, action, reason=""):
    p.history = [*(p.history or []), dict(action=action, actor_id=actor.id, actor_name=actor.full_name,
        at=datetime.now(timezone.utc).isoformat(), user_id=p.user_id, name=p.last_name, level=p.level, reason=reason)]


@router.get("/paths")
def paths(company_id: int, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    # Administrators configure paths; other users can see only their granted Studio modules.
    from app.routers import bmp_permissions as permissions
    company=permissions.scope(db,current_user,company_id)
    if not company: raise HTTPException(403,'Company access denied')
    if current_user.is_global_admin or current_user.is_company_admin:
        return snapshot(db,company)
    allowed=[t for t in permissions.studio_types(db,current_user,company) if any(permissions.rights(db,current_user,company_id,t)[k] for k in ('view_drafts','create_amend'))]
    if not allowed: raise HTTPException(403,"BMP approval path access required")
    return [p for p in snapshot(db,company) if p['production_type'] in allowed]


@router.put("/users/{user_id}")
def assign(user_id: int, company_id: int, payload: Assignment, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = company_scope(db, current_user, company_id, lock=True)
    user = db.query(models.AppUser).filter_by(id=user_id, company_id=company_id).with_for_update().first()
    if not eligible(user, company_id):
        raise HTTPException(400, "Select an active individual company account (not Global Admin)")
    module = payload.production_type
    if not getattr(company, MODULES[module]):
        raise HTTPException(400, "Production module not enabled for company")
    existing = [p for p in positions(db, company_id) if p.production_type == module]
    assigned = next((p for p in existing if p.user_id == user_id), None)
    if not payload.enabled:
        if assigned:
            record(assigned, current_user, "vacated", "Approval permission removed")
            assigned.user_id = None
    elif assigned:
        if assigned.level != payload.level:
            record(assigned, current_user, "level_before_change")
            assigned.level = payload.level
            record(assigned, current_user, "level_changed")
    else:
        for p in existing:
            old = db.get(models.AppUser, p.user_id) if p.user_id is not None else None
            if p.level == payload.level and not eligible(old, company_id):
                raise HTTPException(409, "A vacant position exists at this level. Use Replace approver instead.")
        p = BMPApprovalPosition(company_id=company_id, production_type=module, level=payload.level, user_id=user.id, last_name=user.full_name)
        record(p, current_user, "assigned")
        db.add(p)
    db.commit()
    return snapshot(db, company)


@router.post("/positions/{position_id}/replace")
def replace(position_id: int, company_id: int, payload: Replacement, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = company_scope(db, current_user, company_id, lock=True)
    p = db.query(BMPApprovalPosition).filter_by(id=position_id, company_id=company_id).with_for_update().first()
    if not p or not getattr(company, MODULES[p.production_type]):
        raise HTTPException(404, "Approval position not found")
    user = db.query(models.AppUser).filter_by(id=payload.user_id, company_id=company_id).with_for_update().first()
    if not eligible(user, company_id) or not payload.reason.strip():
        raise HTTPException(400, "Active company replacement and reason required")
    if any(x.id != p.id and x.production_type == p.production_type and x.user_id == user.id for x in positions(db, company_id)):
        raise HTTPException(409, "This user already occupies a position in this path")
    if p.user_id == user.id:
        raise HTTPException(400, "Select a different replacement")
    record(p, current_user, "replaced_previous", payload.reason.strip())
    p.user_id, p.last_name = user.id, user.full_name
    record(p, current_user, "replacement_assigned", payload.reason.strip())
    db.commit()
    return snapshot(db, company)
