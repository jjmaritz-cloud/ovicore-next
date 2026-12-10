from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException
from app.integrations.router import ConnectionIn, create_connection, poultry_path, require_poultry_path, BC_VENDOR


def test_legacy_defaults():
    p=ConnectionIn(name='demo',vendor='iLeader',profile_id=2)
    assert poultry_path(p) and p.direction=='inbound'


def test_bc_planned_draft_without_poultry_profile():
    db=MagicMock()
    p=ConnectionIn(name='BC',vendor=BC_VENDOR,data_category='erp_procurement',direction='bidirectional')
    result=create_connection(1,p,SimpleNamespace(id=7,is_global_admin=True),db)
    row=db.add.call_args.args[0]
    assert row.company_id==1 and row.profile_id is None and row.status=='draft'
    assert result['direction']=='bidirectional' and not result['live_supported']
    with pytest.raises(HTTPException) as e: require_poultry_path(row)
    assert e.value.status_code==409


@pytest.mark.parametrize('category,direction,profile,vendor',[
    ('poultry_production','inbound',None,'iLeader'),
    ('erp_procurement','bidirectional',2,BC_VENDOR),
    ('poultry_production','inbound',2,BC_VENDOR),
    ('poultry_production','outbound',2,'iLeader'),
])
def test_invalid_drafts(category,direction,profile,vendor):
    db=MagicMock()
    p=ConnectionIn(name='demo',vendor=vendor,profile_id=profile,data_category=category,direction=direction)
    with pytest.raises(HTTPException) as e: create_connection(1,p,SimpleNamespace(id=7,is_global_admin=True),db)
    assert e.value.status_code==400
    db.add.assert_not_called()


@pytest.mark.parametrize('category,direction',[('environmental','inbound'),('poultry_production','outbound'),('erp_procurement','bidirectional')])
def test_planned_path_blocks_live(category,direction):
    with pytest.raises(HTTPException) as e: require_poultry_path(SimpleNamespace(vendor='Other',data_category=category,direction=direction))
    assert e.value.status_code==409
