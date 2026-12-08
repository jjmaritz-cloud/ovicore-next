"""LR2 permission boundaries, real route bodies, isolated SQLite and migration validation."""
import importlib.util
import unittest
from datetime import date
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app import models, schemas
from app.routers import bmp_permissions as p, bmp_workflow as w, bmp_approval as a
import test_bmp_workflow_stage7c as workflow

class LR2Test(unittest.TestCase):
    def setUp(self):
        self.f=workflow.WorkflowTest();self.f.setUp()
        self.db=self.f.db; self.api=self.f.api
    def tearDown(self):self.f.tearDown()
    def grant(self,i,kind='Broilers',released=False,drafts=False,create=False,actor=1,revision=None,company=1):
        row=self.db.query(p.BMPPermission).filter_by(user_id=i,company_id=company,production_type=kind).first()
        return p.put_permissions(i,company,p.PermissionUpdate(production_type=kind,view_released=released,view_drafts=drafts,create_amend=create,revision=(row.revision if row else 0) if revision is None else revision,reason='LR2 test'),self.f.user(actor),self.db)
    def assert_denied(self,call,*args,codes=(403,404),**kw):
        with self.assertRaises(HTTPException) as caught: call(*args,**kw)
        self.assertIn(caught.exception.status_code,codes)
        self.db.rollback()
    def versions(self,i,company=1): return self.api['bmp_versions'](company,self.f.user(i),self.db)
    def test_default_deny_including_new_company_admin(self):
        self.assertEqual(self.api['bmp_companies'](self.f.user(5),self.db),[])
        self.assert_denied(self.versions,5)
        self.f.user(5).is_company_admin=True;self.db.commit()
        self.assert_denied(self.versions,5)
        self.assert_denied(self.api['bmp_create'],1,schemas.BMPDraftIn(name='No access',production_type='Broilers',tasks=[]),self.f.user(5),self.db)
        self.assertEqual(self.api['bmp_companies'](self.f.user(5),self.db),[])
    def test_released_only_cannot_read_pending_or_decide(self):
        self.grant(5,released=True);self.f.configure();self.f.submit()
        self.assertEqual([v['id'] for v in self.versions(5)],[self.f.old.id])
        self.assert_denied(w.review,self.f.row.id,1,self.f.user(5),self.db)
        self.assert_denied(self.f.decide,5)
        self.assertFalse(self.versions(5)[0]['can_revise'])
        self.assert_denied(self.api['bmp_action'],self.f.old.id,'revise',1,self.f.old.revision,self.f.user(5),self.db)
    def test_draft_view_only_no_mutations(self):
        self.grant(5,drafts=True)
        self.assertEqual([v['id'] for v in self.versions(5)],[self.f.row.id])
        self.assertFalse(self.versions(5)[0]['can_edit_draft'])
        self.f.configure();self.f.submit()
        view=w.review(self.f.row.id,1,self.f.user(5),self.db)
        self.assertFalse(view['can_decide']);self.assertFalse(view['can_withdraw']);self.assertFalse(view['can_release'])
        self.assert_denied(self.f.decide,5)
        self.assert_denied(self.f.decide,5,'withdraw','not owner')
    def test_create_only_own_drafts_nonadmin_release_and_revocation(self):
        self.grant(5,create=True)
        payload=schemas.BMPDraftIn(name='New own',production_type='Broilers',tasks=[self.f.task],effective_date=date(2020,1,1),change_summary='Test')
        own=self.api['bmp_create'](1,payload,self.f.user(5),self.db)
        self.assertEqual([v['id'] for v in self.versions(5)],[own['id']])
        self.assertTrue(own['can_edit_draft'])
        self.assert_denied(self.api['bmp_action'],self.f.row.id,'archive',1,self.f.row.revision,self.f.user(5),self.db)
        self.f.configure();submitted=self.api['bmp_action'](own['id'],'submit',1,own['revision'],self.f.user(5),self.db)
        self.assertEqual(submitted['status'],'In approval')
        row=self.db.get(models.BMPVersion,own['id'])
        for i in (2,3):w.decide(row.id,1,w.Decision(revision=row.revision,decision='approve'),self.f.user(i),self.db)
        self.grant(5)
        view=w.review(row.id,1,self.f.user(5),self.db);self.assertFalse(view['can_release']);self.assertTrue(view['can_withdraw'])
        self.assert_denied(w.decide,row.id,1,w.Decision(revision=row.revision,decision='release'),self.f.user(5),self.db)
        self.grant(5,create=True,released=True)
        view=w.decide(row.id,1,w.Decision(revision=row.revision,decision='release'),self.f.user(5),self.db)
        self.assertEqual(view['status'],'Approved')
    def test_scope_and_disabled_module(self):
        self.grant(5,kind='Commercial Layers',released=True,drafts=True,create=True)
        self.assertEqual(self.versions(5),[])
        self.assertEqual(self.api['bmp_companies'](self.f.user(5),self.db)[0]['types'],['Commercial Layers'])
        self.assert_denied(self.api['bmp_create'],1,schemas.BMPDraftIn(name='Wrong module',production_type='Broilers',tasks=[]),self.f.user(5),self.db)
        self.assert_denied(self.versions,5,2)
        self.db.get(models.Company,1).enable_layers=False;self.db.commit()
        self.assert_denied(self.versions,5)
    def test_grant_security_audit_and_stale_revision(self):
        self.assert_denied(self.grant,5,create=True,actor=2)
        self.assert_denied(self.grant,4,create=True)
        self.assert_denied(self.grant,5,create=True,actor=4)
        self.assert_denied(self.grant,1,create=True)
        result=self.grant(5,released=True);self.assertEqual(result['permissions'][0]['revision'],1)
        self.assert_denied(self.grant,5,create=True,revision=0,codes=(409,))
        self.grant(5,drafts=True)
        events=self.db.query(p.BMPPermissionEvent).order_by(p.BMPPermissionEvent.id).all()
        self.assertEqual(len(events),2);self.assertEqual(events[-1].event['actor_id'],1)
        self.assertTrue(events[-1].event['before']['view_released']);self.assertTrue(events[-1].event['after']['view_drafts']);self.assertFalse(events[-1].event['after']['view_released'])
        self.assert_denied(p.get_permissions,5,1,self.f.user(2),self.db)
        self.assert_denied(p.get_permissions,4,1,self.f.user(1),self.db)
    def test_existing_locked_approvers_preserved_without_studio_grant(self):
        self.f.configure(((2,2),(5,2),(3,3)));self.f.submit()
        self.assertEqual(self.api['bmp_companies'](self.f.user(2),self.db),[])
        self.assertTrue(w.review(self.f.row.id,1,self.f.user(2),self.db)['can_decide'])
        self.f.decide(5);self.assertFalse(w.review(self.f.row.id,1,self.f.user(3),self.db)['can_decide'])
        self.f.decide(2);self.assertTrue(w.review(self.f.row.id,1,self.f.user(3),self.db)['can_decide'])
        self.f.decide(3);self.f.decide(1,'release')
        self.assertEqual(self.f.row.status,'Approved')
        self.assertEqual(w.review(self.f.row.id,1,self.f.user(2),self.db)['outcome'],'released')
        self.grant(6,drafts=True) # history of released record requires both read grants for nonparticipants
        self.assert_denied(w.review,self.f.row.id,1,self.f.user(6),self.db)
        self.grant(6,drafts=True,released=True);self.assertFalse(w.review(self.f.row.id,1,self.f.user(6),self.db)['can_decide'])
    def test_assignment_catalogue_separate_from_studio(self):
        for kind in ("Broilers","Commercial Rearing","Commercial Layers"): self.grant(6,kind=kind) # operational admin, Studio grants revoked
        self.assert_denied(self.versions,6)
        choices=self.api['bmp_assignment_options'](1,'Broilers',self.f.user(6),self.db)
        self.assertEqual([r['id'] for r in choices],[self.f.old.id]);self.assertNotIn('tasks',choices[0])
        self.assert_denied(self.api['bmp_assignment_options'],2,'Broilers',self.f.user(6),self.db)
        self.assert_denied(self.api['bmp_assignment_options'],1,'Broilers',self.f.user(2),self.db)
    def test_revoked_admin_cannot_decide_or_see_history(self):
        self.f.configure();self.f.submit();self.grant(6)
        self.assert_denied(w.review,self.f.row.id,1,self.f.user(6),self.db)
        self.assert_denied(self.f.decide,6)
        self.assertEqual(self.f.notices(6),[])
    def test_company_transfer_revokes_previous_grants(self):
        self.grant(5,create=True,released=True)
        user=self.f.user(5);admin=self.f.user(7)
        p.revoke_for_identity_change(self.db,user,admin,2,False);user.company_id=2;self.db.commit()
        self.assertFalse(any(p.rights(self.db,user,1,'Broilers').values()))
        p.revoke_for_identity_change(self.db,user,admin,1,False);user.company_id=1;self.db.commit()
        self.assertFalse(any(p.rights(self.db,user,1,'Broilers').values()))
        self.assertEqual(self.db.query(p.BMPPermissionEvent).count(),2)
    def test_migration_preserves_programmes_and_existing_accounts(self):
        # Simulate pre-LR2 schema: drop only new empty test tables, run migration using Alembic operations.
        self.db.close();engine=self.f.engine
        with engine.begin() as conn:
            p.BMPPermissionEvent.__table__.drop(conn);p.BMPPermission.__table__.drop(conn)
            original=conn.execute(text('SELECT id, status, revision FROM bmp_versions ORDER BY id')).all()
            file=Path(__file__).resolve().parents[1]/'migrations/versions/d93c4e720a06_bmp_user_permissions.py'
            spec=importlib.util.spec_from_file_location('lr2_migration',file);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
            with Operations.context(MigrationContext.configure(conn)):
                mod.upgrade()
            self.assertEqual(original,conn.execute(text('SELECT id, status, revision FROM bmp_versions ORDER BY id')).all())
            grants=conn.execute(select(p.BMPPermission.user_id,p.BMPPermission.production_type)).all()
            self.assertEqual(len(grants),12);self.assertEqual({x[0] for x in grants},{1,3,4,6})
            self.assertEqual(len(conn.execute(select(p.BMPPermissionEvent.id)).all()),12)
            self.assertIn('bmp_user_permissions',inspect(conn).get_table_names())
