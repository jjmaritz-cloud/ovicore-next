"""Round-local delegation and independent override review, no live DB."""
import importlib.util
from pathlib import Path
import unittest
from fastapi import HTTPException
from sqlalchemy import inspect, text
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.routers import bmp_permissions as p, bmp_workflow as w
from app import models
import test_bmp_workflow_stage7c as fixtures

class LR34Test(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.WorkflowTest();self.f.setUp();self.db=self.f.db
    def tearDown(self):self.f.tearDown()
    def grant(self,i,delegate=False,substitute=False,override=False,actor=7,kind='Broilers',company=1,revision=None):
        row=self.db.query(p.BMPResolutionAuthority).filter_by(company_id=company,user_id=i,production_type=kind).first()
        return p.put_resolution_authority(i,company,p.ResolutionAuthorityUpdate(production_type=kind,can_delegate=delegate,can_substitute=substitute,can_override=override,revision=(row.revision if row else 0) if revision is None else revision,reason='Qualified reviewer'),self.f.user(actor),self.db)
    def denied(self,fn,*args,codes=(403,404,409,422),**kw):
        with self.assertRaises(HTTPException) as exc:fn(*args,**kw)
        self.assertIn(exc.exception.status_code,codes);self.db.rollback()
    def prepare(self,chain=((2,2),(3,3))):
        self.f.configure(chain);self.f.submit();return self.positions()[0]['id']
    def positions(self):return w.latest(self.db,self.f.row).state['positions']
    def resolve(self,i,position,action='delegate',substitute=None,reason='Annual leave; qualified reviewer confirmed',confirmed=True,revision=None,company=1):
        return w.resolve(self.f.row.id,company,w.Resolution(revision=self.f.row.revision if revision is None else revision,position_id=position,action=action,substitute_id=substitute,reason=reason,confirmed=confirmed),self.f.user(i),self.db)
    def test_default_deny_and_grant_audit(self):
        self.assertFalse(any(p.resolution_rights(self.db,self.f.user(6),1,'Broilers').values()))
        self.assertFalse(any(p.resolution_rights(self.db,self.f.user(7),1,'Broilers').values()))
        self.denied(self.grant,6,delegate=True,actor=6);self.denied(self.grant,5,substitute=True,actor=1)
        self.denied(self.grant,4,substitute=True);self.grant(6,delegate=True);self.denied(self.grant,6,override=True,revision=0)
        self.assertTrue(p.resolution_rights(self.db,self.f.user(6),1,'Broilers')['can_delegate'])
        self.assertFalse(p.resolution_rights(self.db,self.f.user(6),1,'Commercial Layers')['can_delegate'])
        event=self.db.query(p.BMPPermissionEvent).one().event;self.assertEqual(event['actor_id'],7);self.assertTrue(event['after']['can_delegate'])
    def test_delegation_and_release(self):
        self.grant(6,delegate=True);self.grant(5,substitute=True);position=self.prepare()
        rev=self.f.row.revision;view=self.resolve(6,position,substitute=5)
        self.assertEqual(view['positions'][0]['user_id'],2);self.assertEqual(view['positions'][0]['delegation']['user_id'],5)
        self.assertEqual(self.f.notices(1)[0]['waiting'],['User 5']);self.assertFalse(self.f.notices(2));self.assertTrue(self.f.notices(5));self.assertFalse(self.f.notices(3))
        self.assertTrue(w.review(self.f.row.id,1,self.f.user(5),self.db)['can_decide'])
        self.denied(self.f.decide,2);self.denied(self.resolve,6,position,substitute=5,revision=rev)
        self.f.decide(5,comment='Independent review');self.assertEqual(self.positions()[0]['decided_by_id'],5)
        self.f.decide(3);self.f.decide(1,'release');self.assertEqual(self.f.row.status,'Approved')
        old=w.latest(self.db,self.f.row).state;self.assertEqual(old['events'][0]['original_name'],'User 2');self.assertEqual(old['events'][0]['substitute_name'],'User 5');self.assertEqual(old['positions'][0]['decision'],'approve')
    def test_restore_and_revoke(self):
        self.grant(6,delegate=True);self.grant(5,substitute=True);position=self.prepare();self.resolve(6,position,substitute=5)
        self.grant(5);self.assertFalse(self.f.notices(5));self.denied(self.f.decide,5)
        self.resolve(6,position,'restore');self.assertTrue(self.f.notices(2));self.assertNotIn('delegation',self.positions()[0]);self.assertEqual(w.latest(self.db,self.f.row).state['events'][-1]['previous_delegation']['user_id'],5)
        self.f.decide(2);self.denied(self.resolve,6,position,'restore')
    def test_independent_override_progress_and_release(self):
        self.grant(6,override=True);position=self.prepare();view=self.resolve(6,position,'override')
        self.assertEqual(view['positions'][0]['decision'],'override');self.assertEqual(view['positions'][0]['user_id'],2);self.assertEqual(view['positions'][0]['decided_by_id'],6)
        self.assertEqual(self.f.notices(1)[0]['approved'],1);self.assertTrue(self.f.notices(3));self.assertFalse(self.f.notices(2))
        self.denied(self.resolve,6,self.positions()[1]['id'],'override') # one independent signature per round
        self.f.decide(3);self.f.decide(1,'release');self.assertEqual(self.f.row.status,'Approved');self.assertEqual(self.positions()[0]['decision'],'override')
    def test_parallel_delegation_no_double_signature(self):
        self.grant(6,delegate=True,override=True);self.grant(5,substitute=True);self.prepare(((2,2),(3,2)))
        a,b=[x['id'] for x in self.positions()];self.resolve(6,a,substitute=5);self.denied(self.resolve,6,b,substitute=5)
        self.f.decide(5);self.denied(self.resolve,6,b,substitute=5);self.assertEqual(self.f.row.status,'In approval');self.resolve(6,b,'override');self.assertEqual(self.f.row.status,'Review approved')
    def test_security_no_creator_no_chain_no_future_or_cross_company(self):
        for i in (1,2,3,5,6):self.grant(i,delegate=True,substitute=True,override=True)
        first=self.prepare();future=self.positions()[1]['id']
        self.denied(self.resolve,1,first,'override');self.denied(self.resolve,2,first,'override');self.denied(self.resolve,3,first,'override')
        self.denied(self.resolve,6,first,substitute=1);self.denied(self.resolve,6,first,substitute=3);self.denied(self.resolve,6,first,substitute=6)
        self.denied(self.resolve,6,future,'override');self.denied(self.resolve,6,first,'override',company=2);self.denied(self.resolve,6,first,'override',reason=' ');self.denied(self.resolve,6,first,'override',confirmed=False)
        self.denied(self.resolve,5,first,'override') # no draft viewing grant
    def test_rejection_and_changes_never_bypassed(self):
        self.grant(6,delegate=True,override=True);self.grant(5,substitute=True);first=self.prepare()
        self.resolve(6,first,substitute=5);self.f.decide(5,'changes','Need revision');self.denied(self.resolve,6,first,'override')
        self.f.submit();self.assertNotIn('delegation',self.positions()[0]);self.f.decide(2,'reject','Unsafe');self.denied(self.resolve,6,self.positions()[0]['id'],'override');self.denied(self.f.decide,1,'release')
    def test_identity_transfer_revokes_and_no_resurrection(self):
        self.grant(5,substitute=True);u=self.f.user(5);admin=self.f.user(7)
        p.revoke_for_identity_change(self.db,u,admin,2,False);u.company_id=2;self.db.commit()
        p.revoke_for_identity_change(self.db,u,admin,1,False);u.company_id=1;self.db.commit()
        self.assertFalse(p.resolution_rights(self.db,u,1,'Broilers')['can_substitute'])
        self.assertEqual(self.db.query(p.BMPPermissionEvent).count(),2)
    def test_migration_preserves_pending_rounds_and_defaults_denied(self):
        self.prepare();self.db.close()
        with self.f.engine.begin() as c:
            old=c.execute(text('SELECT id,state FROM bmp_review_rounds')).all();p.BMPResolutionAuthority.__table__.drop(c)
            file=Path(__file__).resolve().parents[1]/'migrations/versions/e04d5e720a07_bmp_resolution_authority.py';spec=importlib.util.spec_from_file_location('lr34_migration',file);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
            with Operations.context(MigrationContext.configure(c)):m.upgrade()
            self.assertEqual(c.execute(text('SELECT id,state FROM bmp_review_rounds')).all(),old);self.assertEqual(c.execute(text('SELECT count(*) FROM bmp_resolution_authority')).scalar(),0)
            self.assertIn('bmp_resolution_authority',inspect(c).get_table_names())
