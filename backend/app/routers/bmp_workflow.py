"""BMP version review rounds. All mutations serialized on the owning company row."""
import os
from datetime import datetime, timezone
from copy import deepcopy
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import Column, Integer, String, JSON, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Session
from typing import Literal
from app import models
from app.db import Base, get_db
from app.routers.auth import get_current_user
from app.routers.bmp_approval import MODULES, BMPApprovalPosition, eligible, snapshot
from app.routers import bmp_permissions as permissions

router = APIRouter(prefix='/api/bmp-workflow', tags=['BMP approval workflow'])

class ReviewRound(Base):
    __tablename__ = 'bmp_review_rounds'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id'), nullable=False, index=True)
    version_id = Column(Integer, ForeignKey('bmp_versions.id'), nullable=False, index=True)
    number = Column(Integer, nullable=False)
    state = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint('version_id','number',name='uq_bmp_review_round'),)

class Decision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=1, strict=True)
    decision: Literal['approve','changes','reject','withdraw','release']
    comment: str = Field(default='', max_length=4000)

class Resolution(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=1, strict=True)
    position_id: int = Field(ge=1, strict=True)
    action: Literal['delegate','restore','override']
    reason: str = Field(min_length=1,max_length=4000)
    confirmed: StrictBool
    substitute_id: int | None = Field(default=None,ge=1,strict=True)


def fail(message, code=409):
    raise HTTPException(code,message)

def stamp():
    return datetime.now(timezone.utc).isoformat()

def company_for(db, actor, company_id, lock=False):
    if not actor.active or not (actor.is_global_admin or actor.company_id == company_id):
        fail('Company access denied',403)
    q=db.query(models.Company).filter_by(id=company_id,active=True)
    company=(q.with_for_update() if lock else q).first()
    if not company: fail('Company not found',404)
    return company

def version_for(db, company, version_id, lock=False):
    q=db.query(models.BMPVersion).filter_by(id=version_id,company_id=company.id)
    row=(q.with_for_update() if lock else q).first()
    if not row or not getattr(company,MODULES.get(row.production_type,'invalid'),False):
        fail('BMP version not found',404)
    return row

def latest(db,row):
    return db.query(ReviewRound).filter_by(company_id=row.company_id,version_id=row.id).order_by(ReviewRound.number.desc()).first()

def content(row):
    return dict(name=row.name, production_type=row.production_type, version=row.version, tasks=deepcopy(row.tasks), effective_date=row.effective_date.isoformat() if row.effective_date else None, change_summary=row.change_summary)

def current_level(state):
    return min((p['level'] for p in state['positions'] if p['decision'] is None),default=None)

def effective_user(p):
    return (p.get('delegation') or {}).get('user_id',p['user_id'])


def effective_name(p):
    return (p.get('delegation') or {}).get('name',p['name'])


def completed(p):
    return p['decision'] in ('approve','override')


def available(db,row,p):
    if p.get('delegation'):
        user=db.get(models.AppUser,effective_user(p))
        return eligible(user,row.company_id) and permissions.resolution_rights(db,user,row.company_id,row.production_type)['can_substitute']
    user=db.get(models.AppUser,p['user_id'])
    position=db.query(BMPApprovalPosition).filter_by(id=p['id'],company_id=row.company_id,production_type=row.production_type).first()
    return eligible(user,row.company_id) and bool(position and position.user_id==p['user_id'])

def pending(db,row,state,actor):
    level=current_level(state)
    return row.status=='In approval' and actor.id!=state['creator_id'] and any(effective_user(p)==actor.id and p['level']==level and p['decision'] is None and available(db,row,p) for p in state['positions'])

def submit(db,row,actor,company):
    if row.status!='Draft': fail('Only a saved draft can be submitted')
    if not permissions.can_create(db,actor,row): fail('BMP create/amend permission required',403)
    if row.created_by_user_id!=actor.id: fail('Only the identified creator can submit. Legacy drafts must be recreated by an identified creator.',403)
    if not row.tasks or any(not t.get('instructions','').strip() or not t.get('requires_signoff',True) for t in row.tasks): fail('Every activity requires instructions and sign-off',422)
    if not row.effective_date or not (row.change_summary or '').strip(): fail('Effective date and change summary required',422)
    path=next((p for p in snapshot(db,company) if p['production_type']==row.production_type),None)
    if not path or not path['valid']: fail('Approval path incomplete. Ask a company administrator to configure it.')
    if any(p['user_id']==actor.id for p in path['positions']): fail('Creator cannot be a mandatory approver. Ask another authorised user to create the BMP.')
    previous=latest(db,row)
    state=dict(creator_id=actor.id,creator_name=actor.full_name,submitted_at=stamp(),content=content(row),outcome='pending',positions=[{**p,'decision':None,'comment':'','decided_at':None} for p in path['positions']],events=[])
    db.add(ReviewRound(company_id=row.company_id,version_id=row.id,number=1 if not previous else previous.number+1,state=state))
    row.status='In approval';row.revision+=1

def can_edit_draft(db, row, actor):
    return bool(permissions.can_create(db,actor,row) and row.status == 'Draft' and row.created_by_user_id == actor.id)


_TERMINAL_FLOCK_STATUSES = ('transferred', 'depleted', 'closed', 'cancelled', 'canceled', 'processed', 'completed')


def archive_blocker(db, row, actor):
    """Return (HTTP status, reason) or None. Call under the company lock before writing.

    Deliberately conservative retirement policy: do not make a released programme
    unavailable while assigned to a non-terminal flock or a replacement is in review.
    Legacy records without an identified creator may be retired by company admins
    subject to the same operational protections. This does not change flock snapshots.
    """
    if not permissions.can_create(db,actor,row):
        return 403, 'BMP create/amend permission required'
    if row.created_by_user_id is None and not (actor.is_global_admin or actor.is_company_admin):
        return 403, 'Only an administrator may archive a legacy version'
    if row.status not in ('Draft', 'Approved'):
        return 409, 'Only drafts or released programmes may be archived'
    if row.created_by_user_id is not None and row.created_by_user_id != actor.id:
        return 403, 'Only the identified creator may archive this version'
    if row.status == 'Approved':
        replacement = db.query(models.BMPVersion.id).filter(
            models.BMPVersion.company_id == row.company_id,
            models.BMPVersion.family_key == row.family_key,
            models.BMPVersion.id != row.id,
            models.BMPVersion.status.in_(['In approval', 'Review approved'])).first()
        if replacement:
            return 409, 'A replacement is in approval. Keep the released programme available until review is resolved.'
        model = {'Broilers': models.BroilerPlacementPlan,
                 'Commercial Rearing': models.LayerRearingFlock,
                 'Commercial Layers': models.CommercialLayerFlock}.get(row.production_type)
        if model is not None:
            assigned = db.query(model.id).filter(
                model.company_id == row.company_id,
                model.bmp_snapshot['id'].as_integer() == row.id,
                ~func.lower(func.trim(func.coalesce(model.status, ''))).in_(_TERMINAL_FLOCK_STATUSES)).first()
            if assigned:
                return 409, 'This programme is assigned to an open or planned flock. Release a replacement or close the assignment lifecycle before retirement.'
    return None


def allowed_read(db,actor,row,state):
    return permissions.can_read_round(db,actor,row,state)

def review_payload(db,row,round_,actor):
    state=deepcopy(round_.state)
    for p in state['positions']:
        p['available']=available(db,row,p)
    rounds=[r for r in db.query(ReviewRound).filter_by(company_id=row.company_id,version_id=row.id).order_by(ReviewRound.number.desc()).all() if allowed_read(db,actor,row,r.state)]
    is_current=latest(db,row).number==round_.number
    return dict(version_id=row.id,company_id=row.company_id,revision=row.revision,status=row.status if is_current else 'Historical review',round=round_.number,rounds=[dict(number=r.number,outcome=r.state['outcome']) for r in rounds],**state,resolution=resolution_options(db,row,state,actor) if is_current else dict(can_delegate=False,can_override=False,positions=[],substitutes=[]),can_open_studio=permissions.can_view_version(db,actor,row),can_decide=is_current and pending(db,row,state,actor),can_withdraw=is_current and actor.id==state['creator_id'] and row.status in ('In approval','Review approved'),can_release=is_current and actor.id==state['creator_id'] and row.status=='Review approved' and permissions.can_create(db,actor,row))



def independent(state,actor_id,position_id):
    return actor_id!=state['creator_id'] and not any(
        p['user_id']==actor_id or (p['id']!=position_id and (effective_user(p)==actor_id or p.get('decided_by_id')==actor_id))
        for p in state['positions'])


def resolution_options(db,row,state,actor):
    empty=dict(can_delegate=False,can_override=False,positions=[],substitutes=[])
    if row.status!='In approval' or state['outcome']!='pending' or actor.id==state['creator_id']:
        return empty
    # Management visibility is an explicit prerequisite; a grant alone does not expose drafts.
    if not permissions.rights(db,actor,row.company_id,row.production_type)['view_drafts']:
        return empty
    rights=permissions.resolution_rights(db,actor,row.company_id,row.production_type)
    level=current_level(state)
    targets=[p for p in state['positions'] if p['level']==level and p['decision'] is None and p['user_id']!=actor.id and effective_user(p)!=actor.id]
    if not targets or not (rights['can_delegate'] or rights['can_override']):return empty
    candidates=[]
    if rights['can_delegate']:
        for u in db.query(models.AppUser).filter_by(company_id=row.company_id,active=True,is_global_admin=False).all():
            if u.id!=actor.id and permissions.resolution_rights(db,u,row.company_id,row.production_type)['can_substitute']:
                valid=[p['id'] for p in targets if independent(state,u.id,p['id']) and effective_user(p)!=u.id]
                if valid:candidates.append(dict(id=u.id,name=u.full_name,position_ids=valid))
    return dict(can_delegate=rights['can_delegate'],can_override=rights['can_override'],positions=[dict(id=p['id'],name=p['name'],delegated=bool(p.get('delegation')),can_override=rights['can_override'] and independent(state,actor.id,p['id'])) for p in targets],substitutes=candidates)


@router.post('/versions/{version_id}/resolution')
def resolve(version_id:int,company_id:int,payload:Resolution,current_user:models.AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
    company=company_for(db,current_user,company_id,True)
    db.refresh(current_user)
    company_for(db,current_user,company_id)
    row=version_for(db,company,version_id,True)
    r=latest(db,row)
    if not r or not allowed_read(db,current_user,row,r.state):fail('Review not found',404)
    if row.revision!=payload.revision:fail('Version changed; reload first')
    if row.status!='In approval' or r.state['outcome']!='pending':fail('Only a pending review may be resolved')
    state=deepcopy(r.state);actor=current_user
    if content(row)!=state['content']:fail('Submitted content changed; withdraw and resubmit')
    reason=payload.reason.strip()
    if not reason or not payload.confirmed:fail('Justification and confirmation required',422)
    options=resolution_options(db,row,state,actor)
    target=next((v for v in options['positions'] if v['id']==payload.position_id),None)
    if not target:fail('No authority for this pending position',403)
    p=next(p for p in state['positions'] if p['id']==target['id'])
    event=dict(action=payload.action,actor_id=actor.id,actor_name=actor.full_name,at=stamp(),comment=reason,position_id=p['id'],original_user_id=p['user_id'],original_name=p['name'],previous_delegation=deepcopy(p.get('delegation')))
    if payload.action=='delegate':
        if not options['can_delegate']:fail('Delegation authority required',403)
        candidate=next((u for u in options['substitutes'] if u['id']==payload.substitute_id and p['id'] in u['position_ids']),None)
        if not candidate:fail('Select an independent authorised substitute',403)
        p['delegation']=dict(user_id=candidate['id'],name=candidate['name'],by_id=actor.id,by_name=actor.full_name,at=event['at'],reason=reason)
        event['substitute_id']=candidate['id'];event['substitute_name']=candidate['name']
    elif payload.action=='restore':
        if not options['can_delegate'] or not p.get('delegation'):fail('No delegation to restore or authority missing',403)
        if payload.substitute_id is not None:fail('Unexpected substitute',422)
        p.pop('delegation')
    else:
        if not target['can_override']:fail('Independent override authority required',403)
        if payload.substitute_id is not None:fail('Unexpected substitute',422)
        # An override is an actual personal approval by an authorised independent reviewer,
        # never an unreviewed waiver or a fabricated decision by the absent approver.
        p.update(decision='override',comment=reason,decided_at=event['at'],decided_by=actor.full_name,decided_by_id=actor.id)
        if current_level(state) is None:row.status='Review approved';state['outcome']='approved'
    state['events'].append(event);r.state=state;row.revision+=1;db.commit();db.refresh(row);db.refresh(r)
    return review_payload(db,row,r,actor)


@router.get('/versions/{version_id}')
def review(version_id:int,company_id:int,current_user:models.AppUser=Depends(get_current_user),db:Session=Depends(get_db),round_number:int|None=None):
    company=company_for(db,current_user,company_id)
    row=version_for(db,company,version_id)
    r=latest(db,row) if round_number is None else db.query(ReviewRound).filter_by(company_id=row.company_id,version_id=row.id,number=round_number).first()
    if not r or not allowed_read(db,current_user,row,r.state): fail('Review not found',404)
    return review_payload(db,row,r,current_user)

@router.post('/versions/{version_id}/decision')
def decide(version_id:int,company_id:int,payload:Decision,current_user:models.AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
    company=company_for(db,current_user,company_id,True)
    db.refresh(current_user)
    company_for(db,current_user,company_id)
    row=version_for(db,company,version_id,True)
    r=latest(db,row)
    if not r or not allowed_read(db,current_user,row,r.state): fail('Review not found',404)
    if row.revision!=payload.revision: fail('Version changed; reload first')
    state=deepcopy(r.state); actor=current_user; action=payload.decision; comment=payload.comment.strip()
    if action in ('approve','changes','reject'):
        if not pending(db,row,state,actor): fail('Not your turn or approval position unavailable',403)
        if action!='approve' and not comment: fail('A reason is required',422)
        if content(row)!=state['content']: fail('Submitted content changed; withdraw and resubmit')
        p=next(p for p in state['positions'] if effective_user(p)==actor.id and p['decision'] is None and p['level']==current_level(state))
        p.update(decision=action,comment=comment,decided_at=stamp(),decided_by=actor.full_name,decided_by_id=actor.id)
        if action=='changes': row.status='Draft';state['outcome']='changes'
        elif action=='reject': row.status='Rejected';state['outcome']='rejected'
        elif current_level(state) is None: row.status='Review approved';state['outcome']='approved'
    elif action=='withdraw':
        if actor.id!=state['creator_id'] or row.status not in ('In approval','Review approved'): fail('Only the creator can withdraw an open round',403)
        if not comment: fail('Withdrawal reason required',422)
        row.status='Draft';state['outcome']='withdrawn'
    elif action=='release':
        if actor.id!=state['creator_id'] or not permissions.can_create(db,actor,row): fail('Only the authorised creator can release',403)
        if row.status!='Review approved' or state['outcome']!='approved' or not state['positions'] or any(not completed(p) for p in state['positions']): fail('All mandatory approvals required')
        if content(row)!=state['content']: fail('Submitted content changed; withdraw and resubmit')
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try: today=datetime.now(ZoneInfo(os.getenv('OVICORE_BMP_TIMEZONE','Australia/Sydney'))).date()
        except ZoneInfoNotFoundError: fail('BMP timezone unavailable',503)
        if not row.effective_date or row.effective_date>today: fail('Effective date has not arrived')
        prior=db.query(models.BMPVersion).filter_by(company_id=company_id,family_key=row.family_key,status='Approved').all()
        if any(p.version>=row.version for p in prior): fail('Newer version already released')
        now=datetime.now(timezone.utc).replace(tzinfo=None)
        for p in prior:
            p.status='Superseded';p.superseded_at=now;p.superseded_by_id=row.id;p.revision+=1
        row.status='Approved';row.approved_by=actor.full_name;row.approved_at=now;state['outcome']='released'
    event=dict(action=action,actor_id=actor.id,actor_name=actor.full_name,at=stamp(),comment=comment)
    if action in ('approve','changes','reject'):event.update(position_id=p['id'],original_user_id=p['user_id'],original_name=p['name'],delegated=bool(p.get('delegation')))
    state['events'].append(event)
    r.state=state;row.revision+=1;db.commit();db.refresh(row);db.refresh(r)
    return review_payload(db,row,r,actor)

@router.get('/notifications')
def notifications(company_id:int,current_user:models.AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
    company=company_for(db,current_user,company_id)
    actor=current_user; result=[]
    for row in db.query(models.BMPVersion).filter(models.BMPVersion.company_id==company.id,models.BMPVersion.status.in_(['In approval','Review approved','Draft','Rejected'])).all():
        if not getattr(company,MODULES.get(row.production_type,'invalid'),False): continue
        r=latest(db,row)
        if not r: continue
        state=r.state; label=None
        if pending(db,row,state,actor): label='Approval required'
        elif actor.id==state['creator_id']:
            if row.status=='Review approved': label='Fully approved — release required' if permissions.can_create(db,actor,row) else 'Fully approved — creator access required'
            elif row.status=='Draft' and state['outcome']=='changes': label='Changes requested'
            elif row.status=='Rejected' and not db.query(models.BMPVersion).filter(models.BMPVersion.company_id==company_id,models.BMPVersion.family_key==row.family_key,models.BMPVersion.version>row.version).first(): label='BMP rejected'
            elif row.status=='In approval':
                label='Approval blocked — withdraw and resubmit' if any(p['decision'] is None and not available(db,row,p) for p in state['positions']) else 'In approval'
        if not label and row.status=='In approval' and permissions.rights(db,actor,company_id,row.production_type)['view_drafts'] and any(p['decision'] is None and not available(db,row,p) for p in state['positions']): label='Approval blocked — contact creator'
        if label:
            if actor.id==state['creator_id'] and row.status=='In approval' and label=='In approval':
                if any(p['decision']=='override' for p in state['positions']):label='In approval — override recorded'
                elif any(p.get('delegation') for p in state['positions']):label='In approval — delegated review'
            level=current_level(state)
            waiting=[effective_name(p) for p in state['positions'] if p['decision'] is None and p['level']==level] if row.status=='In approval' else []
            # The current stage started at submission or the last preceding-level approval.
            since=max([state['submitted_at'],*(p['decided_at'] for p in state['positions'] if level is not None and p['level']<level and completed(p) and p.get('decided_at'))]) if waiting else None
            result.append(dict(version_id=row.id,company_id=company.id,name=row.name,version=row.version,production_type=row.production_type,label=label,approved=sum(completed(p) for p in state['positions']),required=len(state['positions']),waiting=waiting,waiting_since=since,action='Review BMP' if pending(db,row,state,actor) else 'Release BMP' if row.status=='Review approved' and actor.id==state['creator_id'] and permissions.can_create(db,actor,row) else 'View BMP'))
    return result


@router.get('/notification-summary')
def notification_summary(company_id:int,current_user:models.AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
    company=company_for(db,current_user,company_id)
    actor=current_user
    items=notifications(company_id,actor,db)
    enabled_types=[module for module,flag in MODULES.items() if getattr(company,flag,False)]
    configured=bool(db.query(BMPApprovalPosition).filter(BMPApprovalPosition.company_id==company_id,BMPApprovalPosition.user_id==actor.id,BMPApprovalPosition.production_type.in_(enabled_types)).first())
    creator=bool(db.query(models.BMPVersion).filter(models.BMPVersion.company_id==company_id,models.BMPVersion.created_by_user_id==actor.id,models.BMPVersion.production_type.in_(enabled_types)).first())
    return dict(eligible=bool(items or configured or creator or any(permissions.rights(db,actor,company_id,t)['create_amend'] for t in enabled_types) or any(permissions.rights(db,actor,company_id,t)['view_drafts'] for t in enabled_types) or any(any(permissions.resolution_rights(db,actor,company_id,t).values()) for t in enabled_types)),items=items)
