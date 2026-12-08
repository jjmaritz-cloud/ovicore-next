"""Run with the real JWT dependency, not the isolated authentication shim."""
import os
os.environ['DATABASE_URL']='sqlite:///:memory:'
import unittest
from fastapi import HTTPException
from app.routers.auth import get_current_user
from app.security import create_access_token
from app.routers import bmp_permissions as p, bmp_workflow as w
import test_bmp_workflow_stage7c as fixtures

class LR34AuthenticatedTest(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.WorkflowTest();self.f.setUp();self.db=self.f.db
    def tearDown(self):self.f.tearDown()
    def actor(self,i):return get_current_user(create_access_token(str(i)),self.db)
    def test_jwt_identity_required_for_exceptional_resolution(self):
        grant=p.ResolutionAuthorityUpdate(production_type='Broilers',can_delegate=False,can_substitute=False,can_override=True,revision=0,reason='Qualified independent review')
        with self.assertRaises(HTTPException):p.put_resolution_authority(6,1,grant,self.actor(6),self.db)
        self.db.rollback();p.put_resolution_authority(6,1,grant,self.actor(7),self.db)
        self.f.configure();self.f.submit();pos=w.latest(self.db,self.f.row).state['positions'][0]['id']
        req=w.Resolution(revision=self.f.row.revision,position_id=pos,action='override',reason='Unavailable approver; personally reviewed',confirmed=True)
        for i in (1,2,3,4,5,7):
            with self.assertRaises(HTTPException):w.resolve(self.f.row.id,1,req,self.actor(i),self.db)
            self.db.rollback()
        view=w.resolve(self.f.row.id,1,req,self.actor(6),self.db)
        self.assertEqual(view['positions'][0]['decided_by_id'],6);self.assertEqual(view['positions'][0]['decision'],'override')
