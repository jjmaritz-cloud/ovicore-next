"""Isolated SQLite tests of the real review engine and existing BMP route bodies.
No live database, authentication token or app startup is used."""
import unittest
from datetime import date, datetime
from pathlib import Path
from fastapi import HTTPException, Depends
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from app.db import Base
from app import models, schemas
from app.routers import bmp_approval as a, bmp_workflow as w, bmp_permissions as p
from test_bmp_action_centre_stage4 import extract

class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite:///:memory:')
        @event.listens_for(self.engine,'connect')
        def fk(conn,_): conn.execute('PRAGMA foreign_keys=ON')
        Base.metadata.create_all(self.engine)
        self.db=Session(self.engine)
        self.db.add_all([models.Company(id=i,company_name=f'C{i}',enable_broilers=True,enable_layers=True,active=True) for i in (1,2)])
        self.db.commit()
        for i,c,admin,glob in [(1,1,True,False),(2,1,False,False),(3,1,True,False),(4,2,True,False),(5,1,False,False),(6,1,True,False),(7,None,True,True)]:
            self.db.add(models.AppUser(id=i,company_id=c,full_name=f'User {i}',email=f'u{i}@test.invalid',active=True,is_global_admin=glob,is_company_admin=admin))
        self.db.commit()
        # Reproduce the LR2 migration grants for existing active Company Admins.
        for i in (1,3,4,6):
            for kind in ("Broilers","Commercial Rearing","Commercial Layers"):
                self.db.add(p.BMPPermission(company_id=self.user(i).company_id,user_id=i,production_type=kind,view_released=True,view_drafts=True,create_amend=True))
        self.db.commit()
        self.author=self.user(1)
        self.task=dict(title='Starter',category='nutrition',age_day=0,instructions='Confirm the approved ration',responsible='Farm Manager',requires_signoff=True)
        self.old=models.BMPVersion(company_id=1,family_key='family',version=1,production_type='Broilers',name='Test',tasks=[self.task],status='Approved',revision=1,created_by='Legacy')
        self.row=models.BMPVersion(company_id=1,family_key='family',version=2,production_type='Broilers',name='Test',tasks=[self.task],status='Draft',revision=1,created_by='User 1',created_by_user_id=1,effective_date=date(2020,1,1),change_summary='Test change')
        self.db.add_all([self.old,self.row]);self.db.commit()
        self.api=dict(models=models,schemas=schemas,Company=models.Company,Session=Session,HTTPException=HTTPException,Depends=Depends,get_current_user=lambda:None,get_db=lambda:None,datetime=datetime,bmp_today=lambda:date.today(),BMP_MODULES=a.MODULES,bmp_workflow=w)
        extract(Path(__file__).resolve().parents[1]/'app/main.py',['bmp_company','bmp_types','bmp_out','bmp_companies','bmp_versions','bmp_assignment_options','bmp_create','bmp_locked','bmp_update','bmp_action'],self.api)
    def tearDown(self): self.db.close();self.engine.dispose()
    def user(self,i):return self.db.get(models.AppUser,i)
    def configure(self,ids=((2,2),(3,3))):
        for i,level in ids:a.assign(i,1,a.Assignment(enabled=True,level=level,production_type='Broilers'),self.author,self.db)
    def submit(self):return self.api['bmp_action'](self.row.id,'submit',1,self.row.revision,self.author,self.db)
    def decide(self,i,decision='approve',comment='',revision=None):
        return w.decide(self.row.id,1,w.Decision(revision=self.row.revision if revision is None else revision,decision=decision,comment=comment),self.user(i),self.db)
    def notices(self,i,company=1):return w.notifications(company,self.user(i),self.db)
    def test_sequence_release_and_notifications(self):
        self.configure();self.submit();self.assertEqual(self.row.status,'In approval');self.assertEqual(self.old.status,'Approved')
        self.assertEqual(self.notices(2)[0]['label'],'Approval required');self.assertFalse(self.notices(3));self.assertFalse(self.notices(5))
        with self.assertRaises(HTTPException):self.decide(3)
        with self.assertRaises(HTTPException):self.decide(1,'release')
        with self.assertRaises(HTTPException):self.decide(7)
        rev=self.row.revision;self.decide(2);self.assertFalse(self.notices(2));self.assertEqual(self.notices(3)[0]['label'],'Approval required')
        with self.assertRaises(HTTPException):self.decide(3,revision=rev)
        self.decide(3);self.assertEqual(self.row.status,'Review approved');self.assertEqual(self.old.status,'Approved')
        self.assertEqual(self.notices(1)[0]['label'],'Fully approved — release required')
        with self.assertRaises(HTTPException):self.decide(3,'release')
        self.decide(1,'release');self.assertEqual(self.row.status,'Approved');self.assertEqual(self.old.status,'Superseded');self.assertFalse(self.notices(1))
        r=w.latest(self.db,self.row);self.assertEqual(r.state['outcome'],'released');self.assertEqual([p['decision'] for p in r.state['positions']],['approve','approve'])
    def test_parallel(self):
        self.configure(((2,1),(5,1),(3,2)));self.submit();self.assertTrue(self.notices(2));self.assertTrue(self.notices(5));self.decide(5);self.assertFalse(self.notices(3));self.decide(2);self.assertTrue(self.notices(3));self.decide(3);self.assertEqual(self.row.status,'Review approved')
    def test_empty_path_and_no_self_approval(self):
        with self.assertRaises(HTTPException):self.submit()
        self.configure(((1,1),(2,2)))
        with self.assertRaises(HTTPException):self.submit()
        self.assertEqual(self.row.status,'Draft')
    def test_legacy_direct_approval_disabled_and_locked_edit(self):
        self.configure()
        with self.assertRaises(HTTPException):self.api['bmp_action'](self.row.id,'approve',1,self.row.revision,self.author,self.db)
        self.submit()
        payload=schemas.BMPDraftUpdate(name='Changed',production_type='Broilers',tasks=[self.task],revision=self.row.revision)
        with self.assertRaises(HTTPException):self.api['bmp_update'](self.row.id,1,payload,self.author,self.db)
        with self.assertRaises(HTTPException):self.api['bmp_action'](self.row.id,'archive',1,self.row.revision,self.author,self.db)
    def test_changes_and_round_history(self):
        self.configure();self.submit()
        with self.assertRaises(HTTPException):self.decide(2,'changes')
        self.decide(2,'changes','Please revise');self.assertEqual(self.row.status,'Draft');self.assertEqual(self.notices(1)[0]['label'],'Changes requested')
        self.row.change_summary='Revised';self.row.revision+=1;self.db.commit();self.submit();r=w.latest(self.db,self.row);self.assertEqual(r.number,2);self.assertEqual(r.state['positions'][0]['decision'],None)
        old=w.review(self.row.id,1,self.author,self.db,round_number=1);self.assertEqual(old['status'],'Historical review');self.assertFalse(old['can_decide']);self.assertEqual(old['positions'][0]['comment'],'Please revise');self.assertEqual(old['content']['change_summary'],'Test change')
    def test_rejected(self):
        self.configure();self.submit();self.decide(2,'reject','Unsafe proposal');self.assertEqual(self.row.status,'Rejected');self.assertEqual(self.old.status,'Approved');self.assertEqual(self.notices(1)[0]['label'],'BMP rejected');self.assertFalse(self.notices(3))
        with self.assertRaises(HTTPException):self.decide(1,'release')
    def test_replacement_requires_new_round(self):
        self.configure();self.submit();p=w.latest(self.db,self.row).state['positions'][0]
        a.replace(p['id'],1,a.Replacement(user_id=5,reason='Replacement'),self.author,self.db)
        self.assertFalse(self.notices(2));self.assertFalse(self.notices(5));self.assertIn('blocked',self.notices(1)[0]['label'])
        with self.assertRaises(HTTPException):self.decide(2)
        with self.assertRaises(HTTPException):self.decide(5)
        self.decide(1,'withdraw','Approver replacement');self.submit();self.assertTrue(self.notices(5));self.assertEqual(w.latest(self.db,self.row).number,2)
    def test_tenant_and_review_scope(self):
        self.configure();self.submit()
        for i in (4,5):
            with self.assertRaises(HTTPException):w.review(self.row.id,1,self.user(i),self.db)
            with self.assertRaises(HTTPException):self.decide(i)
        self.assertEqual(w.notifications(2,self.user(4),self.db),[])
        with self.assertRaises(HTTPException):self.notices(4,1)
    def test_future_release_blocked(self):
        self.row.effective_date=date(2099,1,1);self.db.commit();self.configure();self.submit();self.decide(2);self.decide(3)
        with self.assertRaises(HTTPException):self.decide(1,'release')
        self.assertEqual(self.old.status,'Approved')
    def test_creator_identity_and_legacy(self):
        self.configure();self.row.created_by_user_id=None;self.db.commit()
        with self.assertRaises(HTTPException):self.submit()
        self.row.created_by_user_id=1;self.db.commit()
        with self.assertRaises(HTTPException):self.api['bmp_action'](self.row.id,'submit',1,self.row.revision,self.user(6),self.db)
        payload=schemas.BMPDraftUpdate(name='Changed',production_type='Broilers',tasks=[self.task],revision=self.row.revision)
        with self.assertRaises(HTTPException):self.api['bmp_update'](self.row.id,1,payload,self.user(6),self.db)
    def test_disabled_module(self):
        self.configure();self.submit();self.db.get(models.Company,1).enable_broilers=False;self.db.commit();self.assertFalse(self.notices(2))
        with self.assertRaises(HTTPException):self.decide(2)
    def test_inactive_approver(self):
        self.configure();self.submit();self.user(2).active=False;self.db.commit();self.assertIn('blocked',self.notices(1)[0]['label']);self.assertEqual(self.notices(3)[0]['label'],'Approval blocked — contact creator');self.assertFalse(self.notices(5))
        with self.assertRaises(HTTPException):self.decide(3)
        with self.assertRaises(HTTPException):self.decide(2)
    def test_creator_id_on_new_version(self):
        self.db.delete(self.row);self.db.commit();row=self.api['bmp_action'](self.old.id,'revise',1,self.old.revision,self.author,self.db);self.assertEqual(row['created_by_user_id'],1);self.assertEqual(row['status'],'Draft')

    def test_creator_progress_and_zero_counter_eligibility(self):
        self.configure(((2,2),(5,2),(3,3)))
        self.assertEqual(w.notification_summary(1,self.user(2),self.db),dict(eligible=True,items=[]))
        self.assertEqual(w.notification_summary(2,self.user(4),self.db),dict(eligible=True,items=[]))
        self.submit();n=self.notices(1)[0];self.assertEqual(n['waiting'],['User 2','User 5']);self.assertEqual(n['approved'],0);self.assertEqual(n['required'],3);self.assertEqual(n['action'],'View BMP');self.assertTrue(n['waiting_since'])
        self.decide(5);n=self.notices(1)[0];self.assertEqual(n['waiting'],['User 2']);self.assertEqual(n['approved'],1);self.assertFalse(self.notices(3))
        self.decide(2);n=self.notices(1)[0];self.assertEqual(n['waiting'],['User 3']);self.assertEqual(n['approved'],2)
        self.decide(3);self.assertEqual(self.notices(1)[0]['action'],'Release BMP');self.decide(1,'release');self.assertFalse(self.notices(1))

    def test_three_parallel_approvers_and_tenant_counter(self):
        self.configure(((2,2),(5,2),(6,2),(3,3)))
        self.assertFalse(w.notification_summary(1,self.user(2),self.db)['items'])
        with self.assertRaises(HTTPException):w.notification_summary(1,self.user(4),self.db)
        self.submit();self.assertEqual(len(self.notices(1)[0]['waiting']),3)
        for i in (6,5):
            self.decide(i);self.assertFalse(self.notices(3))
        self.decide(2);self.assertEqual(self.notices(1)[0]['waiting'],['User 3']);self.assertTrue(self.notices(3))
        self.decide(3);self.decide(1,'release')
        historical=w.review(self.row.id,1,self.author,self.db,round_number=1)
        self.assertEqual([p['decision'] for p in historical['positions']],['approve']*4)

    def test_read_only_draft_and_archive_capabilities(self):
        other=self.user(6)
        view=self.api['bmp_out'](self.row,self.db,other)
        self.assertFalse(view['can_edit_draft']);self.assertFalse(view['can_archive'])
        self.assertTrue(self.api['bmp_out'](self.row,self.db,self.author)['can_edit_draft'])
        with self.assertRaises(HTTPException) as caught:
            self.api['bmp_action'](self.row.id,'archive',1,self.row.revision,other,self.db)
        self.assertEqual(caught.exception.status_code,403);self.assertEqual(self.row.status,'Draft')
        self.row.created_by_user_id=None;self.db.commit()
        self.assertFalse(self.api['bmp_out'](self.row,self.db,self.author)['can_edit_draft'])
        payload=schemas.BMPDraftUpdate(name='Changed',production_type='Broilers',tasks=[self.task],revision=self.row.revision)
        with self.assertRaises(HTTPException):self.api['bmp_update'](self.row.id,1,payload,self.author,self.db)
        self.api['bmp_action'](self.row.id,'archive',1,self.row.revision,self.author,self.db)
        self.assertEqual(self.row.status,'Archived')

    def test_released_programme_cannot_be_archived_during_replacement_review(self):
        self.configure();self.submit()
        self.assertFalse(self.api['bmp_out'](self.old,self.db,self.author)['can_archive'])
        with self.assertRaises(HTTPException) as caught:
            self.api['bmp_action'](self.old.id,'archive',1,self.old.revision,self.author,self.db)
        self.assertEqual(caught.exception.status_code,409);self.assertEqual(self.old.status,'Approved')
        self.decide(1,'withdraw','Test withdrawal')
        self.assertTrue(self.api['bmp_out'](self.old,self.db,self.author)['can_archive'])

    def test_released_programme_protected_while_flock_open(self):
        self.db.add(models.BroilerFarm(id=1,company_id=1,farm_name='Test farm',farm_type='broiler',active=True))
        self.db.add(models.BroilerShed(id=1,company_id=1,farm_id=1,shed_name='Test shed',floor_area_m2=100))
        self.db.flush()
        flock=models.BroilerPlacementPlan(company_id=1,farm_id=1,shed_id=1,status='Planned',bmp_snapshot={'id':self.old.id,'version':1,'tasks':[self.task]})
        self.db.add(flock);self.db.commit()
        self.assertFalse(self.api['bmp_out'](self.old,self.db,self.author)['can_archive'])
        with self.assertRaises(HTTPException):self.api['bmp_action'](self.old.id,'archive',1,self.old.revision,self.author,self.db)
        self.assertEqual(self.old.status,'Approved')
        flock.status='Closed';self.db.commit()
        self.api['bmp_action'](self.old.id,'archive',1,self.old.revision,self.author,self.db)
        self.assertEqual(self.old.status,'Archived');self.assertEqual(flock.bmp_snapshot['id'],self.old.id)
