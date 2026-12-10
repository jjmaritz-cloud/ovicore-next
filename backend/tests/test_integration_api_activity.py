from unittest.mock import MagicMock
from app.integrations.activity import record_activity, activity_view


def test_activity_metadata_only():
    db=MagicMock()
    record_activity(db,2,5,7,'connection_test','reference',result={'ok':True,'http_status':200,'elapsed_ms':123,'message':'secret','preview':{'password':'secret'}})
    row=db.add.call_args.args[0]
    assert row.company_id==2 and row.direction=='inbound' and row.status=='success'
    assert row.http_status==200 and row.elapsed_ms==123
    assert 'secret' not in str(activity_view(row))
    db.commit.assert_called_once()


def test_validation_failure_not_success():
    db=MagicMock()
    record_activity(db,2,5,7,'mapping_preview','reference',result={'ok':True,'validation':{'ready':False,'errors':['private']}})
    row=db.add.call_args.args[0]
    assert row.status=='validation_failed' and row.error_code=='mapping_validation_failed'
    assert 'private' not in str(activity_view(row))


def test_probe_failure():
    db=MagicMock()
    record_activity(db,2,5,7,'connection_test','reference',failure='probe_failed',elapsed_ms=100)
    row=db.add.call_args.args[0]
    assert row.status=='failed' and row.http_status is None and row.elapsed_ms==100


def test_list_scopes_company_and_requires_admin(monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException
    import pytest
    from app.integrations.router import list_api_activity
    db=MagicMock()
    db.query.return_value.filter_by.return_value.order_by.return_value.limit.return_value.all.return_value=[]
    db.query.return_value.filter_by.return_value.all.return_value=[]
    assert list_api_activity(2,SimpleNamespace(is_global_admin=True),db).body==b'[]'
    calls=db.query.return_value.filter_by.call_args_list
    assert calls[-2].kwargs=={'company_id':2} and calls[-1].kwargs=={'company_id':2}
    with pytest.raises(HTTPException) as exc:
        list_api_activity(2,SimpleNamespace(is_global_admin=False),db)
    assert exc.value.status_code==403
