"""Physical feed network. No stock or live feed-source assumptions."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import (Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer,
                        JSON, Numeric, String, Text, UniqueConstraint, select)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db import Base
from app.models import Company, BroilerFarm, BroilerShed, UserFarmAccess


def user_has_farm_access(db, user, farm_id):
    # Caller has already scoped the farm to the authorised company.
    return bool(user.is_global_admin or user.is_company_admin or db.query(UserFarmAccess).filter_by(user_id=user.id, farm_id=farm_id).first())


def now():
    return datetime.now(timezone.utc)


class FeedSilo(Base):
    __tablename__ = 'feed_silos'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id'), nullable=False, index=True)
    farm_id = Column(Integer, ForeignKey('broiler_farms.id'), nullable=False, index=True)
    code = Column(String(40), nullable=False)
    name = Column(String(160), nullable=False)
    capacity_t = Column(Numeric(12, 3), nullable=False)
    usable_t = Column(Numeric(12, 3), nullable=False)
    reserve_t = Column(Numeric(12, 3), nullable=False)
    measurement = Column(String(20), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    notes = Column(Text, nullable=False, default='')
    revision = Column(Integer, nullable=False, default=1)
    created_by = Column(Integer, nullable=False)
    updated_by = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (UniqueConstraint('farm_id', 'code', name='uq_feed_silo_farm_code'),
                      CheckConstraint('capacity_t > 0 AND usable_t > 0 AND usable_t <= capacity_t AND reserve_t >= 0 AND reserve_t <= usable_t', name='ck_feed_silo_capacity'))


class FeedSiloShed(Base):
    __tablename__ = 'feed_silo_sheds'
    id = Column(Integer, primary_key=True)
    silo_id = Column(Integer, ForeignKey('feed_silos.id'), nullable=False, index=True)
    shed_id = Column(Integer, ForeignKey('broiler_sheds.id'), nullable=False)
    priority = Column(Integer, nullable=False)
    __table_args__ = (UniqueConstraint('silo_id', 'shed_id', name='uq_feed_silo_shed'),)


class FeedSiloLink(Base):
    __tablename__ = 'feed_silo_links'
    id = Column(Integer, primary_key=True)
    source_id = Column(Integer, ForeignKey('feed_silos.id'), nullable=False, index=True)
    target_id = Column(Integer, ForeignKey('feed_silos.id'), nullable=False)
    priority = Column(Integer, nullable=False)
    __table_args__ = (UniqueConstraint('source_id', 'target_id', name='uq_feed_silo_link'),
                      CheckConstraint('source_id <> target_id', name='ck_feed_silo_link_self'))


class FeedSiloAudit(Base):
    __tablename__ = 'feed_silo_audit'
    id = Column(Integer, primary_key=True)
    silo_id = Column(Integer, ForeignKey('feed_silos.id'), nullable=False, index=True)
    revision = Column(Integer, nullable=False)
    actor_id = Column(Integer, nullable=False)
    changed_at = Column(DateTime(timezone=True), nullable=False, default=now)
    snapshot = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint('silo_id', 'revision', name='uq_feed_silo_audit_revision'),)


TABLES = [FeedSilo.__table__, FeedSiloShed.__table__, FeedSiloLink.__table__, FeedSiloAudit.__table__]


class SiloIn(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    capacity_t: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    usable_t: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    reserve_t: Decimal = Field(ge=0, max_digits=12, decimal_places=3)
    measurement: Literal['Manual', 'Load cell', 'Estimated']
    active: bool = True
    notes: str = Field(default='', max_length=2000)
    shed_ids: list[int] = Field(default_factory=list, max_length=500)
    target_ids: list[int] = Field(default_factory=list, max_length=500)
    revision: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def check(self):
        if self.reserve_t > self.usable_t or self.usable_t > self.capacity_t:
            raise ValueError('Reserve must not exceed usable capacity; usable capacity must not exceed maximum capacity')
        for ids in (self.shed_ids, self.target_ids):
            if len(ids) != len(set(ids)) or any(i <= 0 for i in ids):
                raise ValueError('Connection IDs must be positive and unique')
        self.code = self.code.upper()
        return self


def acyclic(edges):
    """Kahn traversal, including inactive physical silos."""
    graph = {}
    degree = {}
    for a, b in edges:
        graph.setdefault(a, []).append(b)
        degree.setdefault(a, 0)
        degree[b] = degree.get(b, 0) + 1
    ready = [k for k, v in degree.items() if v == 0]
    count = 0
    while ready:
        a = ready.pop(); count += 1
        for b in graph.get(a, []):
            degree[b] -= 1
            if not degree[b]: ready.append(b)
    return count == len(degree)


def make_silo_router(get_db, get_current_user):
    router = APIRouter(prefix='/api/feed-operations/silos', tags=['Feed silo register'])

    def company(db, user, cid):
        if not user.is_global_admin:
            if user.company_id is None or (cid is not None and cid != user.company_id):
                raise HTTPException(403, 'Company access denied')
            cid = user.company_id
        if cid is None: raise HTTPException(400, 'Select a company')
        if not db.query(Company).filter(Company.id == cid, Company.active.is_(True)).first():
            raise HTTPException(404, 'Company not found or inactive')
        return cid

    def farm(db, user, cid, fid, write=False):
        if write and not (user.is_global_admin or user.is_company_admin):
            raise HTTPException(403, 'Administrator required to configure silos')
        q = db.query(BroilerFarm).filter(BroilerFarm.id == fid, BroilerFarm.company_id == cid)
        if write: q = q.with_for_update()
        f = q.first()
        if not f: raise HTTPException(404, 'Farm not found in company')
        if not user_has_farm_access(db, user, fid): raise HTTPException(403, 'Farm access denied')
        if write and not f.active: raise HTTPException(409, 'Farm is inactive')
        return f

    def display(db, s):
        result = {k: getattr(s, k) for k in ('id','company_id','farm_id','code','name','measurement','active','notes','revision','created_by','updated_by')}
        result.update({k: float(getattr(s,k)) for k in ('capacity_t','usable_t','reserve_t')})
        result.update(created_at=s.created_at.isoformat(), updated_at=s.updated_at.isoformat(),
                      shed_ids=[x.shed_id for x in db.query(FeedSiloShed).filter_by(silo_id=s.id).order_by(FeedSiloShed.priority)],
                      target_ids=[x.target_id for x in db.query(FeedSiloLink).filter_by(source_id=s.id).order_by(FeedSiloLink.priority)])
        return result

    @router.get('/farms')
    def farms(company_id: int | None = None, db: Session = Depends(get_db), user=Depends(get_current_user)):
        cid = company(db,user,company_id)
        return [{'id': f.id, 'name': f.farm_name, 'active': f.active} for f in db.query(BroilerFarm).filter_by(company_id=cid).order_by(BroilerFarm.farm_name) if user_has_farm_access(db,user,f.id)]

    @router.get('')
    def read(farm_id: int = Query(gt=0), company_id: int | None = None, db: Session = Depends(get_db), user=Depends(get_current_user)):
        cid = company(db,user,company_id); f = farm(db,user,cid,farm_id)
        return {'farm_active': f.active, 'sheds': [{'id': s.id,'name': s.shed_name,'active': s.active} for s in db.query(BroilerShed).filter_by(company_id=cid,farm_id=farm_id).order_by(BroilerShed.shed_name)],
                'silos': [display(db,s) for s in db.query(FeedSilo).filter_by(company_id=cid,farm_id=farm_id).order_by(FeedSilo.code)]}

    def save(body, db, user, cid, fid, sid=None):
        farm(db,user,cid,fid,True)  # serialize topology edits within farm on PostgreSQL
        silos = {s.id:s for s in db.query(FeedSilo).filter_by(company_id=cid,farm_id=fid)}
        if sid is not None:
            s = silos.get(sid)
            if s is None: raise HTTPException(404, 'Silo not found in farm')
            if body.revision != s.revision: raise HTTPException(409, 'Record changed; reload before editing')
        else:
            if body.revision is not None: raise HTTPException(422, 'New silo cannot have a revision')
            s = FeedSilo(company_id=cid,farm_id=fid,created_by=user.id,revision=1)
        old_sheds = {x.shed_id for x in db.query(FeedSiloShed).filter_by(silo_id=sid)} if sid else set()
        old_targets = {x.target_id for x in db.query(FeedSiloLink).filter_by(source_id=sid)} if sid else set()
        sheds = {x.id:x for x in db.query(BroilerShed).filter_by(company_id=cid,farm_id=fid).order_by(BroilerShed.id).with_for_update()}
        if any(i not in sheds or (not sheds[i].active and i not in old_sheds) for i in body.shed_ids):
            raise HTTPException(422, 'Shed must belong to this farm and be active for new connections')
        if any(i == sid or i not in silos or (not silos[i].active and i not in old_targets) for i in body.target_ids):
            raise HTTPException(422, 'Target must be another silo in this farm, active for new connections')
        if any(x.code == body.code and x.id != sid for x in silos.values()):
            raise HTTPException(409, 'Silo code already exists on this farm')
        for k,v in body.model_dump(exclude={'shed_ids','target_ids','revision'}).items(): setattr(s,k,v)
        s.updated_by = user.id; s.updated_at = now()
        if sid is not None: s.revision += 1
        try:
            db.add(s); db.flush()
            edges = [(a,b) for a,b in db.query(FeedSiloLink.source_id,FeedSiloLink.target_id).filter(FeedSiloLink.source_id.in_(list(silos))).all() if a != s.id]
            edges.extend((s.id,t) for t in body.target_ids)
            if not acyclic(edges): raise HTTPException(422, 'Circular silo supply connections are not permitted')
            db.query(FeedSiloShed).filter_by(silo_id=s.id).delete(synchronize_session=False)
            db.query(FeedSiloLink).filter_by(source_id=s.id).delete(synchronize_session=False)
            db.add_all([FeedSiloShed(silo_id=s.id,shed_id=i,priority=n+1) for n,i in enumerate(body.shed_ids)])
            db.add_all([FeedSiloLink(source_id=s.id,target_id=i,priority=n+1) for n,i in enumerate(body.target_ids)])
            db.flush(); snapshot = display(db,s)
            db.add(FeedSiloAudit(silo_id=s.id,revision=s.revision,actor_id=user.id,snapshot=snapshot))
            db.commit(); return snapshot
        except IntegrityError:
            db.rollback(); raise HTTPException(409, 'Conflicting silo configuration; reload and retry')
        except Exception:
            db.rollback(); raise

    @router.post('', status_code=201)
    def create(body: SiloIn, farm_id: int = Query(gt=0), company_id: int | None = None, db: Session = Depends(get_db), user=Depends(get_current_user)):
        return save(body,db,user,company(db,user,company_id),farm_id)

    @router.put('/{silo_id}')
    def update(silo_id: int, body: SiloIn, farm_id: int = Query(gt=0), company_id: int | None = None, db: Session = Depends(get_db), user=Depends(get_current_user)):
        return save(body,db,user,company(db,user,company_id),farm_id,silo_id)

    @router.get('/{silo_id}/history')
    def history(silo_id: int, farm_id: int = Query(gt=0), company_id: int | None = None, db: Session = Depends(get_db), user=Depends(get_current_user)):
        cid = company(db,user,company_id); farm(db,user,cid,farm_id)
        if not db.query(FeedSilo).filter_by(id=silo_id,company_id=cid,farm_id=farm_id).first(): raise HTTPException(404, 'Silo not found')
        return [dict(revision=x.revision,actor_id=x.actor_id,changed_at=x.changed_at.isoformat(),snapshot=x.snapshot) for x in db.query(FeedSiloAudit).filter_by(silo_id=silo_id).order_by(FeedSiloAudit.revision.desc())]
    return router
