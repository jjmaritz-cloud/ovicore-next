"""LR2: explicit company/module programme permissions. Operational flock access is separate."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import Boolean, Column, ForeignKey, Integer, String, JSON, UniqueConstraint
from sqlalchemy.orm import Session
from app import models
from app.db import Base, get_db
from app.routers.auth import get_current_user
from app.routers.bmp_approval import MODULES, Production, company_scope

router = APIRouter(prefix='/api/bmp-permissions', tags=['BMP programme permissions'])
FIELDS = ('view_released', 'view_drafts', 'create_amend')

class BMPPermission(Base):
    __tablename__ = 'bmp_user_permissions'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(Integer, ForeignKey('app_users.id', ondelete='CASCADE'), nullable=False)
    production_type = Column(String(50), nullable=False)
    view_released = Column(Boolean, nullable=False, default=False)
    view_drafts = Column(Boolean, nullable=False, default=False)
    create_amend = Column(Boolean, nullable=False, default=False)
    revision = Column(Integer, nullable=False, default=1)
    __table_args__ = (UniqueConstraint('company_id','user_id','production_type',name='uq_bmp_user_permission'),)

class BMPPermissionEvent(Base):
    __tablename__ = 'bmp_permission_events'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id'), nullable=False, index=True)
    user_id = Column(Integer, nullable=False)
    production_type = Column(String(50), nullable=False)
    event = Column(JSON, nullable=False)

class PermissionUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    production_type: Production
    view_released: StrictBool
    view_drafts: StrictBool
    create_amend: StrictBool
    revision: int = Field(ge=0, strict=True)
    reason: str = Field(min_length=1, max_length=500)


def scope(db, actor, company_id):
    if not actor.active or not (actor.is_global_admin or actor.company_id == company_id):
        return None
    return db.query(models.Company).filter_by(id=company_id,active=True).first()


def rights(db, actor, company_id, production_type):
    empty = {k: False for k in FIELDS}
    company = scope(db, actor, company_id)
    if not company or not getattr(company, MODULES.get(production_type,'invalid'),False):
        return empty
    if actor.is_global_admin:
        return {k: True for k in FIELDS}
    row = db.query(BMPPermission).filter_by(company_id=company_id,user_id=actor.id,production_type=production_type).first()
    return {k: bool(getattr(row,k)) for k in FIELDS} if row else empty


def studio_types(db, actor, company):
    return [t for t in MODULES if any(rights(db,actor,company.id,t).values())]


def can_create(db, actor, row):
    return rights(db,actor,row.company_id,row.production_type)['create_amend']


def released(row):
    return row.status in ('Approved','Superseded') or (row.status=='Archived' and bool(row.approved_at or row.approved_by))


def can_view_version(db, actor, row):
    r = rights(db,actor,row.company_id,row.production_type)
    if released(row):
        return r['view_released']
    return r['view_drafts'] or (r['create_amend'] and row.created_by_user_id==actor.id)


def can_read_round(db, actor, row, state):
    company=scope(db,actor,row.company_id)
    if not company or not getattr(company,MODULES.get(row.production_type,'invalid'),False):
        return False
    # A locked review assignment grants access to its immutable submission only,
    # not to unrelated programmes or subsequent drafts. Existing rounds survive LR2.
    return bool(actor.id==state['creator_id'] or any(p['user_id']==actor.id for p in state['positions'])
                or (any((p.get('delegation') or {}).get('user_id')==actor.id for p in state['positions']) and resolution_rights(db,actor,row.company_id,row.production_type)['can_substitute'])
                or (rights(db,actor,row.company_id,row.production_type)['view_drafts'] and (not released(row) or rights(db,actor,row.company_id,row.production_type)['view_released'])))


def target_user(db, company_id, user_id, lock=False):
    query = db.query(models.AppUser).filter_by(id=user_id,company_id=company_id,is_global_admin=False)
    user = (query.with_for_update() if lock else query).first()
    if not user:
        raise HTTPException(404,'Company user not found')
    return user


def user_permissions(db, company, user, actor):
    rows={r.production_type:r for r in db.query(BMPPermission).filter_by(company_id=company.id,user_id=user.id).all()}
    result=[]
    for t,flag in MODULES.items():
        if not getattr(company,flag,False): continue
        row=rows.get(t)
        result.append(dict(production_type=t,revision=row.revision if row else 0,
                           **{k:bool(getattr(row,k)) if row else False for k in FIELDS}))
    return dict(user_id=user.id,company_id=company.id,can_edit=bool(actor.id!=user.id and user.active),permissions=result)


@router.get('/users/{user_id}')
def get_permissions(user_id:int, company_id:int, current_user:models.AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
    company=company_scope(db,current_user,company_id)
    return user_permissions(db,company,target_user(db,company_id,user_id),current_user)


@router.put('/users/{user_id}')
def put_permissions(user_id:int, company_id:int, payload:PermissionUpdate,current_user:models.AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
    company=company_scope(db,current_user,company_id,lock=True)
    user=target_user(db,company_id,user_id,lock=True)
    if current_user.id==user.id or not user.active:
        raise HTTPException(403,'Another active company administrator must configure this user')
    if not getattr(company,MODULES[payload.production_type],False):
        raise HTTPException(403,'Production module unavailable')
    reason=payload.reason.strip()
    if not reason: raise HTTPException(422,'A reason is required')
    row=db.query(BMPPermission).filter_by(company_id=company_id,user_id=user_id,production_type=payload.production_type).with_for_update().first()
    if (row.revision if row else 0)!=payload.revision:
        raise HTTPException(409,'Permissions changed; reload before saving')
    before={k:bool(getattr(row,k)) if row else False for k in FIELDS}
    after={k:getattr(payload,k) for k in FIELDS}
    if before!=after:
        if not row:
            row=BMPPermission(company_id=company_id,user_id=user_id,production_type=payload.production_type,revision=0)
            db.add(row)
        for k,v in after.items(): setattr(row,k,v)
        row.revision+=1
        db.add(BMPPermissionEvent(company_id=company_id,user_id=user_id,production_type=payload.production_type,event=dict(
            actor_id=current_user.id,actor_name=current_user.full_name,user_name=user.full_name,at=datetime.now(timezone.utc).isoformat(),reason=reason,before=before,after=after,revision=row.revision)))
        db.commit()
    return user_permissions(db,company,user,current_user)


def revoke_for_identity_change(db, user, actor, next_company_id, next_global):
    """Called in the existing user update transaction; do not revive old tenant grants on return."""
    if user.company_id == next_company_id and bool(user.is_global_admin)==bool(next_global): return
    original_company=user.company_id; original_global=bool(user.is_global_admin)
    company_ids={c for c in (original_company,next_company_id) if c is not None}
    db.query(models.Company).filter(models.Company.id.in_(company_ids)).order_by(models.Company.id).with_for_update().all()
    refreshed=db.query(models.AppUser).filter_by(id=user.id).populate_existing().with_for_update().first()
    if not refreshed or refreshed.company_id!=original_company or bool(refreshed.is_global_admin)!=original_global:
        raise HTTPException(409,'User identity changed; reload before editing')
    for row in db.query(BMPPermission).filter_by(user_id=user.id).with_for_update().all():
        before={k:bool(getattr(row,k)) for k in FIELDS}
        if not any(before.values()): continue
        after={k:False for k in FIELDS}
        for k in FIELDS:setattr(row,k,False)
        row.revision+=1
        db.add(BMPPermissionEvent(company_id=row.company_id,user_id=user.id,production_type=row.production_type,event=dict(
            actor_id=actor.id,actor_name=actor.full_name,user_name=user.full_name,at=datetime.now(timezone.utc).isoformat(),reason='Company or Global Admin identity changed; previous grants revoked',before=before,after=after,revision=row.revision)))

    for row in db.query(BMPResolutionAuthority).filter_by(user_id=user.id).with_for_update().all():
        before={k:bool(getattr(row,k)) for k in RESOLUTION_FIELDS}
        if not any(before.values()): continue
        after=dict.fromkeys(RESOLUTION_FIELDS,False)
        for k in RESOLUTION_FIELDS:setattr(row,k,False)
        row.revision+=1
        db.add(BMPPermissionEvent(company_id=row.company_id,user_id=user.id,production_type=row.production_type,event=dict(kind='resolution_authority',actor_id=actor.id,actor_name=actor.full_name,user_name=user.full_name,at=datetime.now(timezone.utc).isoformat(),reason='Company or Global Admin identity changed; exceptional authority revoked',before=before,after=after,revision=row.revision)))


# LR3/4: separate exceptional approval authority, default-deny for everyone.
RESOLUTION_FIELDS = ('can_delegate', 'can_substitute', 'can_override')

class BMPResolutionAuthority(Base):
    __tablename__ = 'bmp_resolution_authority'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(Integer, ForeignKey('app_users.id', ondelete='CASCADE'), nullable=False)
    production_type = Column(String(50), nullable=False)
    can_delegate = Column(Boolean, nullable=False, default=False)
    can_substitute = Column(Boolean, nullable=False, default=False)
    can_override = Column(Boolean, nullable=False, default=False)
    revision = Column(Integer, nullable=False, default=1)
    __table_args__ = (UniqueConstraint('company_id','user_id','production_type',name='uq_bmp_resolution_authority'),)

class ResolutionAuthorityUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    production_type: Production
    can_delegate: StrictBool
    can_substitute: StrictBool
    can_override: StrictBool
    revision: int = Field(ge=0, strict=True)
    reason: str = Field(min_length=1,max_length=500)


def resolution_rights(db, actor, company_id, production_type):
    empty = dict.fromkeys(RESOLUTION_FIELDS, False)
    company = scope(db,actor,company_id)
    if not company or actor.is_global_admin or not getattr(company,MODULES.get(production_type,'invalid'),False):
        return empty
    row=db.query(BMPResolutionAuthority).filter_by(company_id=company_id,user_id=actor.id,production_type=production_type).first()
    return {k:bool(getattr(row,k)) for k in RESOLUTION_FIELDS} if row else empty


def resolution_grants(db,company,user,actor):
    rows={r.production_type:r for r in db.query(BMPResolutionAuthority).filter_by(company_id=company.id,user_id=user.id).all()}
    return dict(can_edit=bool(actor.is_global_admin and actor.id!=user.id and user.active), permissions=[dict(production_type=t,revision=rows[t].revision if t in rows else 0,**{k:bool(getattr(rows[t],k)) if t in rows else False for k in RESOLUTION_FIELDS}) for t,flag in MODULES.items() if getattr(company,flag,False)])

@router.get('/resolution-users/{user_id}')
def get_resolution_authority(user_id:int,company_id:int,current_user:models.AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
    company=company_scope(db,current_user,company_id)
    return resolution_grants(db,company,target_user(db,company_id,user_id),current_user)

@router.put('/resolution-users/{user_id}')
def put_resolution_authority(user_id:int,company_id:int,payload:ResolutionAuthorityUpdate,current_user:models.AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
    company=company_scope(db,current_user,company_id,lock=True)
    db.refresh(current_user)
    company_scope(db,current_user,company_id)
    user=target_user(db,company_id,user_id,lock=True)
    if not current_user.is_global_admin or current_user.id==user.id or not user.active:
        raise HTTPException(403,'Only Global Admin may grant exceptional approval authority to an active company user')
    if not getattr(company,MODULES[payload.production_type],False): raise HTTPException(403,'Production module unavailable')
    reason=payload.reason.strip()
    if not reason: raise HTTPException(422,'A reason is required')
    row=db.query(BMPResolutionAuthority).filter_by(company_id=company_id,user_id=user_id,production_type=payload.production_type).with_for_update().first()
    if (row.revision if row else 0)!=payload.revision: raise HTTPException(409,'Authority changed; reload before saving')
    before={k:bool(getattr(row,k)) if row else False for k in RESOLUTION_FIELDS}
    after={k:getattr(payload,k) for k in RESOLUTION_FIELDS}
    if before!=after:
        if not row:
            row=BMPResolutionAuthority(company_id=company_id,user_id=user_id,production_type=payload.production_type,revision=0);db.add(row)
        for k,v in after.items():setattr(row,k,v)
        row.revision+=1
        db.add(BMPPermissionEvent(company_id=company_id,user_id=user_id,production_type=payload.production_type,event=dict(kind='resolution_authority',actor_id=current_user.id,actor_name=current_user.full_name,user_name=user.full_name,at=datetime.now(timezone.utc).isoformat(),reason=reason,before=before,after=after,revision=row.revision)))
        db.commit()
    return resolution_grants(db,company,user,current_user)
