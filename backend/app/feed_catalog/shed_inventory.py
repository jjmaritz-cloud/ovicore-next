"""Shed-level allocated capacity and append-only physical stock observations."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, Integer, ForeignKey, Numeric, DateTime, String, CheckConstraint
from sqlalchemy.orm import Session
from app.db import Base
from app.models import Company, BroilerFarm, BroilerShed
from app.feed_catalog.silos import user_has_farm_access

class ShedFeedCapacity(Base):
    __tablename__ = 'shed_feed_capacity'
    shed_id = Column(Integer, ForeignKey('broiler_sheds.id'), primary_key=True)
    capacity_t = Column(Numeric(12,3), nullable=False)
    actor_id = Column(Integer, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (CheckConstraint('capacity_t > 0', name='ck_shed_feed_capacity_positive'),)

class ShedFeedObservation(Base):
    __tablename__ = 'shed_feed_observations'
    id = Column(Integer, primary_key=True)
    shed_id = Column(Integer, ForeignKey('broiler_sheds.id'), nullable=False, index=True)
    stock_t = Column(Numeric(12,3), nullable=False)
    kind = Column(String(20), nullable=False)
    notes = Column(String(500), nullable=False)
    actor_id = Column(Integer, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (CheckConstraint('stock_t >= 0', name='ck_shed_feed_stock_nonnegative'), CheckConstraint("kind IN ('opening','stocktake')", name='ck_shed_feed_kind'))

class CapacityIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    capacity_t: Decimal = Field(gt=0,max_digits=12,decimal_places=3)

class StockIn(BaseModel):
    model_config = ConfigDict(extra='forbid',str_strip_whitespace=True)
    stock_t: Decimal = Field(ge=0,max_digits=12,decimal_places=3)
    kind: Literal['opening','stocktake']
    notes: str = Field(default='',max_length=500)

def now(): return datetime.now(timezone.utc)

def make_shed_feed_router(get_db,get_current_user):
    router=APIRouter(prefix='/api/feed-operations/shed-inventory',tags=['Shed feed inventory'])
    def scope(db,user,cid,fid):
        if not user.is_global_admin:
            if user.company_id is None or (cid is not None and cid!=user.company_id): raise HTTPException(403,'Company access denied')
            cid=user.company_id
        if cid is None: raise HTTPException(400,'Select a company')
        if not db.query(Company).filter_by(id=cid,active=True).first(): raise HTTPException(404,'Company not found')
        f=db.query(BroilerFarm).filter_by(id=fid,company_id=cid).first()
        if not f: raise HTTPException(404,'Farm not found')
        if not user_has_farm_access(db,user,fid): raise HTTPException(403,'Farm access denied')
        return cid,f
    def shed(db,user,cid,fid,sid,write=False):
        cid,f=scope(db,user,cid,fid)
        q=db.query(BroilerShed).filter_by(id=sid,company_id=cid,farm_id=fid)
        if write: q=q.with_for_update()
        s=q.first()
        if not s: raise HTTPException(404,'Shed not found')
        if write and (not f.active or not s.active): raise HTTPException(409,'Inactive farm or shed')
        return s
    def latest(db,sid):
        return db.query(ShedFeedObservation).filter_by(shed_id=sid).order_by(ShedFeedObservation.id.desc()).first()
    def obs(x):
        return dict(id=x.id,stock_t=float(x.stock_t),kind=x.kind,notes=x.notes,actor_id=x.actor_id,recorded_at=x.recorded_at.isoformat()) if x else None
    @router.get('')
    def read(farm_id:int=Query(gt=0),company_id:int|None=None,db:Session=Depends(get_db),user=Depends(get_current_user)):
        cid,f=scope(db,user,company_id,farm_id)
        rows=[]
        for s in db.query(BroilerShed).filter_by(company_id=cid,farm_id=farm_id).order_by(BroilerShed.shed_name):
            c=db.get(ShedFeedCapacity,s.id)
            rows.append(dict(id=s.id,name=s.shed_name,active=s.active,capacity_t=float(c.capacity_t) if c else None,latest=obs(latest(db,s.id))))
        return dict(farm_active=f.active,sheds=rows)
    @router.put('/{sid}/capacity')
    def capacity(sid:int,body:CapacityIn,farm_id:int=Query(gt=0),company_id:int|None=None,db:Session=Depends(get_db),user=Depends(get_current_user)):
        if not (user.is_global_admin or user.is_company_admin): raise HTTPException(403,'Administrator required')
        shed(db,user,company_id,farm_id,sid,True)
        last=latest(db,sid)
        if last and last.stock_t>body.capacity_t: raise HTTPException(422,'Capacity is below last recorded stock')
        c=db.get(ShedFeedCapacity,sid)
        if c is None: c=ShedFeedCapacity(shed_id=sid);db.add(c)
        c.capacity_t=body.capacity_t;c.actor_id=user.id;c.updated_at=now();db.commit()
        return {'saved':True}
    @router.post('/{sid}/stock',status_code=201)
    def stock(sid:int,body:StockIn,farm_id:int=Query(gt=0),company_id:int|None=None,db:Session=Depends(get_db),user=Depends(get_current_user)):
        shed(db,user,company_id,farm_id,sid,True)
        c=db.get(ShedFeedCapacity,sid)
        if c is None: raise HTTPException(409,'Configure allocated capacity first')
        if body.stock_t>c.capacity_t: raise HTTPException(422,'Stock exceeds allocated capacity')
        last=latest(db,sid)
        if (last is None)!=(body.kind=='opening'): raise HTTPException(409,'Use opening stock for first entry; stocktake thereafter')
        x=ShedFeedObservation(shed_id=sid,stock_t=body.stock_t,kind=body.kind,notes=body.notes,actor_id=user.id,recorded_at=now());db.add(x);db.commit();db.refresh(x);return obs(x)
    @router.get('/{sid}/history')
    def history(sid:int,farm_id:int=Query(gt=0),company_id:int|None=None,db:Session=Depends(get_db),user=Depends(get_current_user)):
        shed(db,user,company_id,farm_id,sid)
        return [obs(x) for x in db.query(ShedFeedObservation).filter_by(shed_id=sid).order_by(ShedFeedObservation.id.desc()).limit(200)]
    return router
