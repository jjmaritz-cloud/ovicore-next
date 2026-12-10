import hashlib
from uuid import uuid4
from time import monotonic
from .activity import APIActivity, record_activity, activity_view
from datetime import datetime, timezone
from fastapi import Request
from pydantic import ValidationError
from .secure_config import SecureConfig, ConfigError, ConfigUnavailable, seal
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import Company, BroilerShed, BroilerFarm
from app.routers.auth import get_current_user
from .engine import MAX_BYTES, METRICS, read_rows, normalize_day, normalize_value
from .models import ImportProfile, ImportBatch, Observation
from .connections import APIConnection
from typing import Literal
from pydantic import ConfigDict

router = APIRouter(prefix='/api/admin/integrations', tags=['Integrations'])

class MetricMapping(BaseModel):
    column: str = Field(min_length=1,max_length=160)
    unit: str = Field(min_length=1,max_length=20)

class ProfileIn(BaseModel):
    name: str = Field(min_length=1,max_length=120)
    source: str = Field(min_length=1,max_length=120)
    date_column: str = Field(min_length=1,max_length=160)
    date_format: str = '%Y-%m-%d'
    shed_column: str = Field(min_length=1,max_length=160)
    shed_map: dict[str,int]
    metrics: dict[str,MetricMapping]

def authorize(db,user,company_id):
    if not user.is_global_admin:
        raise HTTPException(403,'Global Admin access required')
    if not db.query(Company).filter_by(id=company_id,active=True).first():
        raise HTTPException(404,'Active company not found')

def company_sheds(db,company_id):
    return db.query(BroilerShed).join(BroilerFarm, BroilerFarm.id==BroilerShed.farm_id).filter(BroilerShed.company_id==company_id,BroilerFarm.company_id==company_id).all()

def serialize(p):
    return {'id':p.id,'name':p.name,'source':p.source,'config':p.config}

@router.get('/{company_id}')
def settings(company_id:int, user=Depends(get_current_user),db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    return {'metrics':METRICS,'sheds':[{'id':s.id,'name':s.shed_name,'farm_id':s.farm_id} for s in company_sheds(db,company_id)],'profiles':[serialize(p) for p in db.query(ImportProfile).filter_by(company_id=company_id).order_by(ImportProfile.id).all()], 'history':[{'id':b.id,'filename':b.filename,'profile_id':b.profile_id,'summary':b.summary,'created_at':b.created_at} for b in db.query(ImportBatch).filter_by(company_id=company_id).order_by(ImportBatch.id.desc()).limit(30)]}

@router.post('/{company_id}/profiles')
def create_profile(company_id:int,payload:ProfileIn,user=Depends(get_current_user),db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    if not payload.name.strip() or not payload.source.strip() or payload.date_format not in {'%Y-%m-%d','%d/%m/%Y','%d-%m-%Y'}:
        raise HTTPException(400,'Invalid profile name, source or date format')
    ids={s.id for s in company_sheds(db,company_id)}
    if not payload.shed_map or len(payload.shed_map)>1000 or any(not k.strip() or k!=k.strip() or v not in ids for k,v in payload.shed_map.items()):
        raise HTTPException(400,'Shed mapping must contain exact external IDs and sheds in this company')
    if not payload.metrics or any(k not in METRICS or m.unit not in METRICS[k] for k,m in payload.metrics.items()):
        raise HTTPException(400,'Invalid metric/unit mapping')
    # Silo inventory needs independent physical silo identity; not a shed metric.
    if 'silo_stock_kg' in payload.metrics:
        raise HTTPException(400,'Physical silo mapping is not available in V1')
    p=ImportProfile(company_id=company_id,name=payload.name.strip(),source=payload.source.strip().casefold(),config=payload.model_dump(),actor_id=user.id)
    db.add(p)
    try:
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,'Profile name already exists')
    return serialize(p)

@router.post('/{company_id}/import')
async def ingest(company_id:int,profile_id:int=Form(...),commit:bool=Form(False),preview_sha256:str=Form(''),file:UploadFile=File(...),user=Depends(get_current_user),db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    profile=db.query(ImportProfile).filter_by(id=profile_id,company_id=company_id).first()
    if not profile: raise HTTPException(404,'Profile not found')
    content=await file.read(MAX_BYTES+1)
    digest=hashlib.sha256(content).hexdigest()
    if commit and preview_sha256!=digest: raise HTTPException(409,'Preview the same file before committing')
    try:
        headers,rows=read_rows(file.filename or '',content)
    except Exception:
        raise HTTPException(400,'Invalid or oversized CSV/XLSX; verify headers and limits')
    c=profile.config
    required={c['date_column'],c['shed_column']}|{m['column'] for m in c['metrics'].values()}
    if not required.issubset(headers): raise HTTPException(400,'Missing columns: '+', '.join(sorted(required-set(headers))))
    valid_sheds={s.id for s in company_sheds(db,company_id)}
    errors=[]; candidates={}; unchanged=0
    for n,row in rows:
        try:
            day=normalize_day(row.get(c['date_column'],''),c['date_format'])
            shed=c['shed_map'].get(row.get(c['shed_column'],'').strip())
            if shed not in valid_sheds: raise ValueError('unmapped or unavailable shed')
            for metric,m in c['metrics'].items():
                raw=row.get(m['column'],'').strip()
                if not raw: continue
                val=normalize_value(metric,m['unit'],raw)
                key=(shed,day,metric)
                if key in candidates: raise ValueError('duplicate shed/date/metric in file')
                candidates[key]=(val,{'row':n,'external_shed':row[c['shed_column']],'raw_date':row[c['date_column']],'column':m['column'],'unit':m['unit'],'value':raw})
        except (ValueError,KeyError,OverflowError) as e:
            errors.append(f'Row {n}: {e}')
    if not candidates: errors.append('No mapped observations found')
    if candidates:
        days=[k[1] for k in candidates]
        existing=db.query(Observation).filter(Observation.company_id==company_id,Observation.source==profile.source,Observation.day>=min(days),Observation.day<=max(days)).all()
        for o in existing:
            k=(o.shed_id,o.day,o.metric)
            if k in candidates:
                if o.value==candidates[k][0]: unchanged+=1; del candidates[k]
                else: errors.append(f'Existing observation conflicts: shed {o.shed_id}, {o.day}, {o.metric}')
    result={'sha256':digest,'rows':len(rows),'new':len(candidates),'unchanged':unchanged,'errors':errors[:100],'error_count':len(errors),'committed':False,'sample':[{'shed_id':k[0],'date':str(k[1]),'metric':k[2],'value':v[0]} for k,v in list(candidates.items())[:25]]}
    if errors or not commit: return result
    batch=ImportBatch(company_id=company_id,profile_id=profile.id,filename=(file.filename or '')[:255],sha256=digest,actor_id=user.id,summary={k:result[k] for k in ('rows','new','unchanged')})
    try:
        db.add(batch); db.flush()
        for (shed,day,metric),(value,raw) in candidates.items():
            db.add(Observation(company_id=company_id,batch_id=batch.id,source=profile.source,shed_id=shed,day=day,metric=metric,value=value,raw=raw))
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,'Concurrent import conflict; preview again')
    result['committed']=True; result['batch_id']=batch.id
    return result


class ConnectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    vendor: str = Field(min_length=1, max_length=120)
    profile_id: int | None = Field(default=None,gt=0)
    data_category: Literal['poultry_production','environmental','erp_procurement','inventory','financial','documents','other'] = 'poultry_production'
    direction: Literal['inbound','outbound','bidirectional'] = 'inbound'
    interval_minutes: Literal[15,30,60,360,1440] = 60


BC_VENDOR = 'Microsoft Dynamics 365 Business Central'


def poultry_path(c):
    return (getattr(c,'data_category','poultry_production') == 'poultry_production'
            and getattr(c,'direction','inbound') == 'inbound'
            and c.vendor.strip().casefold() != BC_VENDOR.casefold())


def bc_auth_path(c):
    return (getattr(c,'data_category',None) == 'erp_procurement'
            and c.vendor.strip().casefold() == BC_VENDOR.casefold())


def require_configuration_path(c):
    if not bc_auth_path(c):
        require_poultry_path(c)


def require_poultry_path(c):
    if not poultry_path(c):
        raise HTTPException(409,'This connection category or direction is planned only; live configuration and mapping are not enabled')


def connection_view(c):
    return {"id":c.id,"name":c.name,"vendor":c.vendor,"profile_id":c.profile_id,"data_category":getattr(c,"data_category","poultry_production"),"direction":getattr(c,"direction","inbound"),"live_supported":poultry_path(c),"oauth_supported":bc_auth_path(c),"interval_minutes":c.interval_minutes,"status":c.status,"endpoint_host":c.endpoint_host,"auth_type":c.auth_type,"configured":bool(c.encrypted_config),"mapping_saved":bool(getattr(c,"api_mapping",None)),"config_actor_id":c.config_actor_id,"config_updated_at":c.config_updated_at}


@router.get('/{company_id}/connections')
def list_connections(company_id:int,user=Depends(get_current_user),db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    return [connection_view(c) for c in db.query(APIConnection).filter_by(company_id=company_id).order_by(APIConnection.id).all()]


@router.post('/{company_id}/connections',status_code=201)
def create_connection(company_id:int,payload:ConnectionIn,user=Depends(get_current_user),db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    if not payload.name.strip() or not payload.vendor.strip():
        raise HTTPException(400,'Name and vendor are required')
    if payload.vendor.strip().casefold() == BC_VENDOR.casefold() and payload.data_category != 'erp_procurement':
        raise HTTPException(400,'Business Central requires ERP & Procurement category')
    if poultry_path(payload):
        if payload.profile_id is None:
            raise HTTPException(400,'A poultry mapping profile is required')
        if not db.query(ImportProfile).filter_by(company_id=company_id,id=payload.profile_id).first():
            raise HTTPException(404,'Profile not found in selected company')
    elif payload.profile_id is not None:
        raise HTTPException(400,'Planned connections cannot use poultry mapping profiles')
    c=APIConnection(company_id=company_id,profile_id=payload.profile_id,data_category=payload.data_category,direction=payload.direction,name=payload.name.strip(),vendor=payload.vendor.strip(),interval_minutes=payload.interval_minutes,actor_id=user.id,status='draft')
    db.add(c)
    try:
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,'Connection name already exists or profile no longer available')
    return connection_view(c)


async def secure_config_body(request: Request) -> SecureConfig:
    # Custom header + JSON: reject simple cross-origin form submissions. Never echo validation input.
    if request.headers.get('X-OviCore-Integration') != '1' or request.headers.get('content-type','').split(';')[0].strip().lower() != 'application/json':
        raise HTTPException(415, 'Integration configuration requires JSON and the integration request header')
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 16384:
            raise HTTPException(413, 'Configuration request too large')
        data.extend(chunk)
    try:
        return SecureConfig.model_validate_json(data)
    except (ValidationError, ValueError):
        raise HTTPException(400, 'Invalid configuration or authentication fields') from None


def scoped_connection(db, company_id, connection_id):
    c = db.query(APIConnection).filter_by(company_id=company_id, id=connection_id).with_for_update().first()
    if not c:
        raise HTTPException(404, 'Connection not found in selected company')
    return c


@router.put('/{company_id}/connections/{connection_id}/configuration')
def configure_connection(company_id:int, connection_id:int, payload:SecureConfig=Depends(secure_config_body), user=Depends(get_current_user), db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    c = scoped_connection(db,company_id,connection_id)
    require_configuration_path(c)
    if bc_auth_path(c) != (payload.auth_type == 'oauth_client'):
        raise HTTPException(400,'OAuth client credentials are required for Business Central only')
    try:
        host, token = seal(payload,company_id,connection_id)
    except ConfigError as exc:
        raise HTTPException(400,str(exc)) from None
    except ConfigUnavailable as exc:
        raise HTTPException(503,str(exc)) from None
    if poultry_path(c):
        c.api_mapping = None
    c.endpoint_host = host
    c.auth_type = payload.auth_type
    c.encrypted_config = token
    c.config_actor_id = user.id
    c.config_updated_at = datetime.now(timezone.utc)
    db.commit()
    return connection_view(c)


@router.delete('/{company_id}/connections/{connection_id}/configuration')
def clear_connection_configuration(company_id:int, connection_id:int, request:Request, user=Depends(get_current_user), db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    if request.headers.get('X-OviCore-Integration') != '1':
        raise HTTPException(400,'Integration request header required')
    c = scoped_connection(db,company_id,connection_id)
    require_configuration_path(c)
    if poultry_path(c):
        c.api_mapping = None
    c.endpoint_host = c.auth_type = c.encrypted_config = None
    c.config_actor_id = user.id
    c.config_updated_at = datetime.now(timezone.utc)
    db.commit()
    return connection_view(c)


@router.get('/{company_id}/api-activity')
def list_api_activity(company_id:int,user=Depends(get_current_user),db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    from fastapi.responses import JSONResponse
    from fastapi.encoders import jsonable_encoder
    rows=db.query(APIActivity).filter_by(company_id=company_id).order_by(APIActivity.id.desc()).limit(100).all()
    connections=db.query(APIConnection).filter_by(company_id=company_id).all()
    names={c.id:c.name for c in connections}
    return JSONResponse(jsonable_encoder([dict(activity_view(r),connection_name=names.get(r.connection_id)) for r in rows]),headers={'Cache-Control':'no-store'})


@router.post('/{company_id}/connections/{connection_id}/test')
def test_api_connection(company_id:int, connection_id:int, request:Request, user=Depends(get_current_user), db:Session=Depends(get_db)):
    import os
    from .secure_config import unseal
    from .live_test import run_probe, ProbeError
    authorize(db,user,company_id)
    if request.headers.get('X-OviCore-Integration') != '1':
        raise HTTPException(400,'Integration request header required')
    if os.getenv('OVICORE_INTEGRATION_LIVE_TEST_ENABLED') != '1':
        raise HTTPException(503,'Manual API connection testing is disabled by the deployment administrator.')
    c = db.query(APIConnection).filter_by(company_id=company_id,id=connection_id).first()
    if not c:
        raise HTTPException(404,'Connection not found in selected company')
    require_configuration_path(c)
    if c.status != 'draft' or not c.encrypted_config:
        raise HTTPException(409,'A configured draft connection is required')
    try:
        config = unseal(c.encrypted_config,company_id,connection_id)
    except ConfigError as exc:
        raise HTTPException(400,str(exc)) from None
    except ConfigUnavailable as exc:
        raise HTTPException(503,str(exc)) from None
    oauth = bc_auth_path(c)
    if oauth != (config.auth_type == 'oauth_client'):
        raise HTTPException(409,'Stored authentication does not match connection category')
    if oauth and os.getenv('OVICORE_INTEGRATION_OAUTH_TEST_ENABLED') != '1':
        raise HTTPException(503,'OAuth testing is disabled by the deployment administrator.')
    activity = 'authentication_test' if oauth else 'connection_test'
    actor_id=user.id
    correlation_id=str(uuid4())
    start=monotonic()
    # No transaction or row lock held during network I/O. Audit writes only.
    db.rollback()
    try:
        if oauth:
            from .oauth_test import run_oauth_test
            result=run_oauth_test(config)
        else:
            result=run_probe(config)
    except ProbeError as exc:
        record_activity(db,company_id,connection_id,actor_id,activity,correlation_id,failure='probe_failed',elapsed_ms=round((monotonic()-start)*1000))
        raise HTTPException(502,str(exc)) from None
    record_activity(db,company_id,connection_id,actor_id,activity,correlation_id,result=result)
    return result


from .api_mapping import DraftMapping, validate_mapping

@router.get('/{company_id}/connections/{connection_id}/mapping')
def get_api_mapping(company_id:int, connection_id:int, user=Depends(get_current_user), db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    c=db.query(APIConnection).filter_by(company_id=company_id,id=connection_id).first()
    if not c: raise HTTPException(404,'Connection not found in selected company')
    require_poultry_path(c)
    return {'mapping':c.api_mapping}


async def mapping_body(request:Request)->DraftMapping:
    if request.headers.get('X-OviCore-Integration') != '1' or request.headers.get('content-type','').split(';')[0].strip().lower() != 'application/json':
        raise HTTPException(415,'Mapping requires JSON and the integration request header')
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>65536: raise HTTPException(413,'Mapping request too large')
        data.extend(chunk)
    try: return DraftMapping.model_validate_json(data)
    except (ValidationError,ValueError): raise HTTPException(400,'Invalid draft mapping') from None


@router.put('/{company_id}/connections/{connection_id}/mapping')
def save_api_mapping(company_id:int, connection_id:int, payload:DraftMapping=Depends(mapping_body), user=Depends(get_current_user), db:Session=Depends(get_db)):
    authorize(db,user,company_id)
    c=scoped_connection(db,company_id,connection_id)
    require_poultry_path(c)
    if c.status!='draft' or not c.encrypted_config or not c.config_updated_at:
        raise HTTPException(409,'A configured draft connection is required')
    try: revision=datetime.fromisoformat(payload.config_revision)
    except ValueError: raise HTTPException(400,'Invalid configuration revision') from None
    if revision != c.config_updated_at:
        raise HTTPException(409,'Connection settings changed; refresh and test again')
    try: validate_mapping(payload,{s.id for s in company_sheds(db,company_id)})
    except ValueError as exc: raise HTTPException(400,str(exc)) from None
    c.api_mapping={**payload.model_dump(),'saved_by':user.id,'saved_at':datetime.now(timezone.utc).isoformat()}
    db.commit()
    return {'mapping':c.api_mapping}


@router.post('/{company_id}/connections/{connection_id}/preview')
def preview_api_mapping(company_id:int, connection_id:int, request:Request, user=Depends(get_current_user), db:Session=Depends(get_db)):
    import os
    from .secure_config import unseal
    from .live_test import run_probe, ProbeError
    authorize(db,user,company_id)
    if request.headers.get('X-OviCore-Integration') != '1':
        raise HTTPException(400,'Integration request header required')
    if os.getenv('OVICORE_INTEGRATION_LIVE_TEST_ENABLED') != '1':
        raise HTTPException(503,'Manual API testing is disabled')
    c=db.query(APIConnection).filter_by(company_id=company_id,id=connection_id).first()
    if not c: raise HTTPException(404,'Connection not found in selected company')
    require_poultry_path(c)
    if c.status!='draft' or not c.encrypted_config or not c.api_mapping or not c.config_updated_at:
        raise HTTPException(409,'Save a configured draft mapping first')
    try:
        mapping=DraftMapping.model_validate({k:v for k,v in c.api_mapping.items() if k not in {'saved_by','saved_at'}})
        if datetime.fromisoformat(mapping.config_revision)!=c.config_updated_at:
            raise ValueError('Stale mapping')
        valid_sheds={s.id for s in company_sheds(db,company_id)}
        validate_mapping(mapping,valid_sheds)
    except (ValueError,ValidationError):
        raise HTTPException(409,'Mapping is invalid or stale; review and save it again') from None
    try:
        config=unseal(c.encrypted_config,company_id,connection_id)
    except ConfigError as exc:
        raise HTTPException(400,str(exc)) from None
    except ConfigUnavailable as exc:
        raise HTTPException(503,str(exc)) from None
    # Recheck the snapshot after network I/O; do not show stale results.
    snapshot=(c.config_updated_at,c.encrypted_config,c.api_mapping)
    actor_id=user.id
    correlation_id=str(uuid4())
    start=monotonic()
    db.rollback()
    try: result=run_probe(config,mapping,valid_sheds)
    except ProbeError as exc:
        record_activity(db,company_id,connection_id,actor_id,'mapping_preview',correlation_id,failure='probe_failed',elapsed_ms=round((monotonic()-start)*1000))
        raise HTTPException(502,str(exc)) from None
    authorize(db,user,company_id)
    current=db.query(APIConnection).filter_by(company_id=company_id,id=connection_id).first()
    if not current or (current.config_updated_at,current.encrypted_config,current.api_mapping)!=snapshot or current.status!='draft':
        record_activity(db,company_id,connection_id,actor_id,'mapping_preview',correlation_id,result=result,failure='configuration_changed')
        raise HTTPException(409,'Connection changed during preview; retry')
    if valid_sheds!={s.id for s in company_sheds(db,company_id)}:
        record_activity(db,company_id,connection_id,actor_id,'mapping_preview',correlation_id,result=result,failure='shed_scope_changed')
        raise HTTPException(409,'Company sheds changed during preview; retry')
    from fastapi.responses import JSONResponse
    record_activity(db,company_id,connection_id,actor_id,'mapping_preview',correlation_id,result=result)
    return JSONResponse(result,headers={'Cache-Control':'no-store'})
