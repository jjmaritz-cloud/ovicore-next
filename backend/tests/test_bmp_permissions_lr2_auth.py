"""Run with the real project's JWT dependency (no substituted authentication)."""
import os
os.environ['DATABASE_URL']='sqlite:///:memory:'
import unittest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db import Base
from app import models
from app.routers import bmp_permissions as p, bmp_workflow as w
from app.routers.auth import get_current_user
from app.security import create_access_token

class LR2AuthenticatedTest(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite:///:memory:');Base.metadata.create_all(self.engine);self.db=Session(self.engine)
        self.db.add_all([models.Company(id=i,company_name=f'Tenant {i}',active=True,enable_broilers=True) for i in (1,2)]);self.db.commit()
        self.db.add_all([models.AppUser(id=1,company_id=1,full_name='Administrator',email='admin@test.invalid',active=True,is_company_admin=True),models.AppUser(id=2,company_id=1,full_name='Farm',email='farm@test.invalid',active=True),models.AppUser(id=3,company_id=2,full_name='Other company',email='other@test.invalid',active=True,is_company_admin=True)]);self.db.commit()
    def tearDown(self):self.db.close();self.engine.dispose()
    def actor(self,i):return get_current_user(create_access_token(str(i)),self.db)
    def test_authentication_rejects_invalid_missing_and_inactive_accounts(self):
        for token in (None,'not-a-jwt',create_access_token('999')):
            with self.assertRaises(HTTPException) as caught:get_current_user(token,self.db)
            self.assertEqual(caught.exception.status_code,401)
        token=create_access_token('2');self.db.get(models.AppUser,2).active=False;self.db.commit()
        with self.assertRaises(HTTPException) as caught:get_current_user(token,self.db)
        self.assertEqual(caught.exception.status_code,401)
    def test_real_jwt_identity_does_not_grant_cross_tenant_or_admin_rights(self):
        actor=self.actor(2);self.assertFalse(any(p.rights(self.db,actor,1,'Broilers').values()))
        for who in (actor,self.actor(3)):
            with self.assertRaises(HTTPException) as caught:p.get_permissions(2,1,who,self.db)
            self.assertEqual(caught.exception.status_code,403)
        admin=self.actor(1)
        p.put_permissions(2,1,p.PermissionUpdate(production_type='Broilers',view_released=True,view_drafts=False,create_amend=False,revision=0,reason='Authenticated grant test'),admin,self.db)
        self.assertTrue(p.rights(self.db,self.actor(2),1,'Broilers')['view_released'])
        self.assertFalse(any(p.rights(self.db,self.actor(2),2,'Broilers').values()))
        with self.assertRaises(HTTPException):w.notifications(2,self.actor(2),self.db)
