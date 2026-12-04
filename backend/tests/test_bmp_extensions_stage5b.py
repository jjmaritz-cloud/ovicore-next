import unittest
from datetime import date, timedelta
from app import bmp_activities as ops, schemas, models
from fastapi import HTTPException
import test_bmp_action_centre_stage4 as existing
import test_bmp_reminders_stage5a as reminders

class ExtensionTests(unittest.TestCase):
    def test_extension_and_history(self):
        h=reminders.HATCH; due=h+timedelta(days=10); revised=due+timedelta(days=5)
        state=ops.activate(reminders.SNAP,h,h,None,{},'initial')
        r=state['records'][0]; actor={'user_id':1,'account_name':'Admin'}
        updated=ops.extend_deadline(state,r['id'],due,revised,due,actor,'now','low weight')
        u=updated['records'][0]
        self.assertEqual(r['due_date'],due.isoformat())
        self.assertEqual(u['original_due_date'],due.isoformat())
        self.assertEqual(u['due_date'],revised.isoformat())
        self.assertEqual(u['deadline_extensions'][0]['approved_by'],actor)
        self.assertFalse(ops.notification_state(u,u['reminder_policy'],due+timedelta(days=2))['escalation_due'])
        self.assertTrue(ops.notification_state(u,u['reminder_policy'],revised+timedelta(days=2))['escalation_due'])
        legacy={k:v for k,v in u.items() if k!='reminder_policy'}
        self.assertEqual(ops.resolve_policy(legacy,reminders.SNAP,[],h),u['reminder_policy'])
        with self.assertRaises(ValueError): ops.extend_deadline(updated,r['id'],due,revised,due,actor,'now','repeat')
        for bad in (due,due-timedelta(days=1)):
            with self.assertRaises(ValueError): ops.extend_deadline(state,r['id'],due,bad,due,actor,'now','reason')
        with self.assertRaises(ValueError): ops.extend_deadline(state,r['id'],due,revised,due,actor,'now',' ')
        final=ops.complete(updated,r['id'],due,due,actor,'signed','done')['records'][0]
        self.assertEqual(final['status'],'completed'); self.assertEqual(final['deadline_extensions'],u['deadline_extensions'])
    def test_approved_future_task_survives_version_reconciliation(self):
        h=reminders.HATCH; due=h+timedelta(days=10)
        state=ops.activate(reminders.SNAP,h,h,None,{},'initial')
        state=ops.extend_deadline(state,state['records'][0]['id'],due,due+timedelta(days=2),h,{},'now','reason')
        next_state=ops.activate({**reminders.SNAP,'id':2,'version':2},h,h,state,{},'next')
        self.assertEqual(len(next_state['records']),1)
        self.assertEqual(next_state['records'][0]['deadline_extensions'],state['records'][0]['deadline_extensions'])

class ExtensionScopeTests(unittest.TestCase):
    def test_admin_only_and_tenant_scope(self):
        f=existing.ActionCentreTest(); f.setUp(); self.addCleanup(f.tearDown)
        existing.extract(existing.APP/'main.py',['bmp_extend_layer_deadline'],f.api)
        f.assign(1,None)
        item=next(i for i in f.centre(f.farm)['items'] if i['display_status']=='due')
        self.assertFalse(item['can_extend_deadline'])
        due=date.fromisoformat(item['due_date']); revised=due+timedelta(days=4)
        payload=schemas.BMPDeadlineExtensionIn(activity_id=item['id'],expected_due_date=due,revised_due_date=revised,reason='Test',confirmed=True)
        route=f.api['bmp_extend_layer_deadline']
        for user in (f.farm,f.other):
            with self.assertRaises(HTTPException) as err: route('rearing',1,1,payload,user,f.db)
            self.assertEqual(err.exception.status_code,403);f.db.rollback()
        response=route('rearing',1,1,payload,f.admin,f.db)
        r=next(r for r in response['records'] if r['id']==item['id'])
        self.assertEqual(r['due_date'],revised.isoformat());self.assertTrue(r['can_extend_deadline'])
        self.assertEqual(r['deadline_extensions'][0]['approved_by']['user_id'],f.admin.id)
        self.assertEqual(f.db.get(models.LayerRearingFlock,1).bmp_snapshot,f.snapshot)
        with self.assertRaises(HTTPException): route('rearing',1,1,payload,f.admin,f.db)
        f.db.rollback()
