import unittest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException
from app import models
from app.db import Base
from app.routers import bmp_approval as a, bmp_permissions  # register LR2 metadata

class ApprovalPathTest(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite:///:memory:')
        @event.listens_for(self.engine,'connect')
        def fk(conn, _): conn.execute('PRAGMA foreign_keys=ON')
        Base.metadata.create_all(self.engine)
        self.db=sessionmaker(bind=self.engine)()
        self.db.add_all([models.Company(id=i,company_name=f'C{i}',enable_broilers=True,enable_layers=True,active=True) for i in (1,2)])
        self.db.commit()
        for i,c,admin in [(1,1,True),(2,1,False),(3,1,False),(4,2,True),(5,1,False)]:
            self.db.add(models.AppUser(id=i,company_id=c,full_name=f'User {i}',email=f'u{i}@test.invalid',active=True,is_global_admin=False,is_company_admin=admin))
        self.db.commit();self.admin=self.db.get(models.AppUser,1)
    def tearDown(self): self.db.close();self.engine.dispose()
    def assign(self,u,level=1,enabled=True,module='Broilers',actor=None):
        return a.assign(u,1,a.Assignment(enabled=enabled,level=level,production_type=module),actor or self.admin,self.db)
    def broilers(self):return next(p for p in a.paths(1,self.admin,self.db) if p['production_type']=='Broilers')
    def test_sequence_parallel_and_module_separation(self):
        self.assign(2,2);self.assign(3,1);self.assign(5,1);self.assign(2,3,module='Commercial Layers')
        p=self.broilers();self.assertTrue(p['valid']);self.assertEqual([x['level'] for x in p['positions']],[1,1,2]);self.assertEqual(len(p['positions']),3)
    def test_vacancy_and_replace(self):
        self.assign(2);self.assign(2,enabled=False);p=self.broilers();self.assertFalse(p['valid']);self.assertEqual(p['positions'][0]['status'],'Vacant')
        with self.assertRaises(HTTPException):self.assign(3)
        a.replace(p['positions'][0]['id'],1,a.Replacement(user_id=3,reason='Replacement'),self.admin,self.db)
        self.assertTrue(self.broilers()['valid']);self.assertEqual(len(self.db.query(a.BMPApprovalPosition).first().history),4)
    def test_deactivated_user(self):
        self.assign(2);self.db.get(models.AppUser,2).active=False;self.db.commit();self.assertFalse(self.broilers()['valid']);self.assertEqual(self.broilers()['positions'][0]['status'],'Inactive')
    def test_tenant_and_permissions(self):
        for actor in [self.db.get(models.AppUser,2),self.db.get(models.AppUser,4)]:
            with self.assertRaises(HTTPException):self.assign(3,actor=actor)
            with self.assertRaises(HTTPException):a.paths(1,actor,self.db)
        with self.assertRaises(HTTPException):self.assign(4)
        self.assign(2);p=self.broilers()['positions'][0]
        with self.assertRaises(HTTPException):a.replace(p['id'],1,a.Replacement(user_id=4,reason='wrong tenant'),self.admin,self.db)
    def test_deleted_user(self):
        self.assign(2); self.db.delete(self.db.get(models.AppUser,2));self.db.commit();self.assertFalse(self.broilers()['valid']);self.assertEqual(self.broilers()['positions'][0]['status'],'Vacant')
