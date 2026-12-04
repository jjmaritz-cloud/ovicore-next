import unittest
from datetime import date, timedelta
from app import bmp_activities as ops
import test_bmp_action_centre_stage4 as existing

HATCH = date(2026, 1, 1)
TASK = dict(title='Feed change', category='nutrition', age_day=10,
            reminder_enabled=True, reminder_lead_days=3, remind_on_due=True,
            remind_overdue=True, escalation_after_days=2, escalation_role='Area Manager')
SNAP = dict(id=1, version=1, tasks=[TASK])

class ReminderTests(unittest.TestCase):
    def setUp(self):
        self.state = ops.activate(SNAP,HATCH,HATCH,None,{},'time')
        self.record = self.state['records'][0]
        self.policy = self.record['reminder_policy']
    def at(self, offset, policy=None, record=None):
        return ops.notification_state(record or self.record, self.policy if policy is None else policy, HATCH+timedelta(days=offset))
    def test_boundaries_and_repeat_reads(self):
        for day,status,escalate in [(6,'none',False),(7,'advance',False),(9,'advance',False),(10,'due',False),(11,'overdue',False),(12,'overdue',True),(13,'overdue',True)]:
            with self.subTest(day=day):
                r=self.at(day); self.assertEqual(r['reminder_status'],status); self.assertEqual(r['escalation_due'],escalate); self.assertEqual(r,self.at(day))
        self.assertEqual(self.at(12)['escalation_role'],'Area Manager')
        self.assertEqual(self.at(12)['escalation_due_date'],'2026-01-13')
        self.assertEqual(len(self.state['records']),1)
    def test_disabled_and_independent_escalation(self):
        self.assertFalse(self.at(20,{**self.policy,'enabled':False})['escalation_due'])
        r=self.at(12,{**self.policy,'overdue':False}); self.assertEqual(r['reminder_status'],'none');self.assertTrue(r['escalation_due'])
        self.assertEqual(self.at(10,{**self.policy,'on_due':False})['reminder_status'],'none')
    def test_completion_and_supersession(self):
        completed=ops.complete(self.state,self.record['id'],HATCH+timedelta(days=12),HATCH+timedelta(days=12),{},'time','')['records'][0]
        for record in (completed,{**self.record,'status':'superseded'}):
            r=self.at(13,record=record);self.assertFalse(r['escalation_due']);self.assertEqual(r['reminder_status'],'none')
    def test_legacy_original_version_and_ambiguity(self):
        old={k:v for k,v in self.record.items() if k!='reminder_policy'}
        new={**SNAP,'id':2,'tasks':[{**TASK,'escalation_after_days':9}]}
        self.assertEqual(ops.resolve_policy(old,new,[{'previous':SNAP,'assigned':new}],HATCH),self.policy)
        self.assertIsNone(ops.resolve_policy(old,new,[],HATCH))
        self.assertIsNone(ops.resolve_policy(old,{**SNAP,'tasks':[TASK,TASK]},[],HATCH))
    def test_range_and_recurring_legacy(self):
        for task in ({**TASK,'schedule_type':'range','end_age_day':14},{**TASK,'schedule_type':'recurring','end_age_day':14,'interval_days':2}):
            snap={**SNAP,'tasks':[task]}
            for r in ops.activate(snap,HATCH,HATCH,None,{},'time')['records']:
                legacy={k:v for k,v in r.items() if k!='reminder_policy'}
                self.assertEqual(ops.resolve_policy(legacy,snap,[],HATCH),self.policy)

class EscalationScopeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = existing.ActionCentreTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        for name in ("db", "api", "farm", "admin", "other", "glob", "assign", "centre"):
            setattr(self, name, getattr(self.fixture, name))
    def test_escalation_scope(self):
        self.assign(1,None)
        from app import models, schemas
        from fastapi import HTTPException
        flock=self.db.get(models.LayerRearingFlock,1)
        state=flock.bmp_activity_state
        due=next(r for r in state['records'] if r['title']=='Due')
        flock.bmp_activity_state={**state,'records':[{**r,'reminder_policy':ops.reminder_policy(TASK)} if r['id']==due['id'] else r for r in state['records']]}
        self.db.commit()
        self.api['bmp_today']=lambda: date(2026,11,30)
        items=[i for i in self.centre(self.farm)['items'] if i['escalation_due']]
        self.assertEqual([i['id'] for i in items],[due['id']])
        self.assertEqual([i['id'] for i in self.centre(self.farm)['items'] if i['escalation_due']],[due['id']])
        self.assertIn(due['id'],[i['id'] for i in self.centre(self.admin)['items'] if i['escalation_due']])
        with self.assertRaises(HTTPException):self.centre(self.other,1)
        self.assertNotIn(due['id'],[i['id'] for i in self.centre(self.glob,2)['items']])
        self.api['bmp_complete_layer']('rearing',1,1,schemas.BMPActivityCompletionIn(activity_id=due['id'],actual_date=date(2026,11,30),confirmed=True,comments='done'),self.farm,self.db)
        self.assertNotIn(due['id'],[i['id'] for i in self.centre(self.farm)['items']])
