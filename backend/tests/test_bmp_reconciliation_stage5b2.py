"""Stage 5B.2B: pure schedule tests plus isolated SQLite tests of the actual route bodies."""
import copy
import unittest
from datetime import date, timedelta
from fastapi import HTTPException
from app import bmp_activities as ops, models, schemas
import test_bmp_action_centre_stage4 as existing

HATCH = date(2026, 1, 1)
CUTOFF = HATCH + timedelta(days=10)
ACTOR = {'user_id': 1, 'account_name': 'Administrator'}
POLICY = dict(reminder_enabled=True, remind_overdue=True, escalation_after_days=2, escalation_role='Area Manager')
TASKS = [dict(title='Vaccine', category='vaccination', age_day=2, **POLICY),
         dict(title='Window', category='management', age_day=1, end_age_day=11, schedule_type='range'),
         dict(title='Repeat', category='management', age_day=1, end_age_day=13, interval_days=3, schedule_type='recurring'),
         dict(title='Optional', category='management', age_day=1, requires_signoff=False)]
SNAP = dict(id=11, version=1, tasks=TASKS)

class ScheduleHistoryTests(unittest.TestCase):
    def test_initial_history_separate_from_due_and_recurring(self):
        state=ops.activate(SNAP,HATCH,CUTOFF,None,ACTOR,'initial',include_initial_history=True)
        hist=[r for r in state['records'] if r['status']=='historical_unverified']
        self.assertEqual(len(hist),4) # vaccine and three recurring occurrences
        self.assertEqual({r['title'] for r in hist},{'Vaccine','Repeat'})
        self.assertEqual(len([r for r in state['records'] if r['status']=='pending']),3)
        self.assertEqual(state['initial_history_cutoff'],CUTOFF.isoformat())
        self.assertTrue(all(r['historical_cutoff']==CUTOFF.isoformat() for r in hist))
        for record in hist:
            self.assertFalse(ops.notification_state(record,record['reminder_policy'],CUTOFF)['escalation_due'])
            self.assertNotIn('actual_date',record)
        self.assertEqual(state,ops.activate(SNAP,HATCH,CUTOFF,state,ACTOR,'repeat',include_initial_history=True))

    def test_legacy_backfill_idempotent_and_ambiguous(self):
        original=ops.activate(SNAP,HATCH,CUTOFF,None,ACTOR,'legacy')
        snapshot=copy.deepcopy(SNAP)
        updated=ops.backfill_initial_history(original,SNAP,HATCH,[],ACTOR,'review')
        self.assertEqual(len(updated['records']),7)
        self.assertEqual(updated['records'][:len(original['records'])],original['records'])
        self.assertIs(updated,ops.backfill_initial_history(updated,SNAP,HATCH,[],ACTOR,'repeat'))
        self.assertEqual(SNAP,snapshot)
        for hatch,history in [(HATCH+timedelta(days=1),[]),(HATCH,[{'assigned':SNAP},{'previous':SNAP,'assigned':SNAP}])]:
            blocked=ops.backfill_initial_history(original,SNAP,hatch,history,ACTOR,'review')
            self.assertTrue(blocked['historical_review_required']); self.assertEqual(blocked['records'],original['records'])

    def test_resolution_lifecycle_and_original_deadline(self):
        state=ops.activate(SNAP,HATCH,CUTOFF,None,ACTOR,'initial',include_initial_history=True)
        before=copy.deepcopy(state)
        r=next(r for r in state['records'] if r['title']=='Vaccine'); due=date.fromisoformat(r['due_date'])
        for action,expected,reason in [('exempt','pending','reason'),('reopen','historical_unverified',' '),('unknown','historical_unverified','reason')]:
            with self.assertRaises(ValueError):ops.resolve_activity(state,r['id'],expected,due,action,ACTOR,'now',reason)
        reopened=ops.resolve_activity(state,r['id'],'historical_unverified',due,'reopen',ACTOR,'now','Still applicable')
        current=next(x for x in reopened['records'] if x['id']==r['id'])
        self.assertEqual(current['status'],'pending');self.assertEqual(current['due_date'],r['due_date'])
        self.assertTrue(ops.notification_state(current,current['reminder_policy'],CUTOFF)['escalation_due'])
        extended=ops.extend_deadline(reopened,r['id'],due,CUTOFF+timedelta(days=2),CUTOFF,ACTOR,'extended','reason')
        current=next(x for x in extended['records'] if x['id']==r['id'])
        with self.assertRaises(ValueError):ops.resolve_activity(extended,r['id'],'pending',due,'exempt',ACTOR,'now','stale')
        exempted=ops.resolve_activity(extended,r['id'],'pending',date.fromisoformat(current['due_date']),'exempt',ACTOR,'approved','No longer applicable')
        current=next(x for x in exempted['records'] if x['id']==r['id'])
        self.assertEqual(current['status'],'exempted');self.assertEqual(current['original_due_date'],r['due_date'])
        self.assertEqual(len(current['resolution_history']),2);self.assertEqual(len(current['deadline_extensions']),1)
        self.assertNotIn('actual_date',current);self.assertFalse(ops.notification_state(current,current['reminder_policy'],CUTOFF+timedelta(days=20))['escalation_due'])
        with self.assertRaises(ValueError):ops.complete(exempted,r['id'],CUTOFF,CUTOFF,ACTOR,'now','done')
        with self.assertRaises(ValueError):ops.complete(state,r['id'],due,CUTOFF,ACTOR,'now',' ')
        confirmed=ops.complete(state,r['id'],due,CUTOFF,ACTOR,'signed','Vaccination register ref 1')
        current=next(x for x in confirmed['records'] if x['id']==r['id'])
        self.assertEqual(current['historical_resolution']['action'],'confirmed_completed')
        self.assertEqual(current['actual_date'],due.isoformat()); self.assertEqual(state,before)

    def test_history_does_not_suppress_new_future_occurrence(self):
        initial=ops.activate(SNAP,HATCH,CUTOFF,None,ACTOR,'initial',include_initial_history=True)
        new={**SNAP,'id':12,'version':2,'tasks':[{**TASKS[0],'age_day':20}]}
        current=ops.activate(new,HATCH,CUTOFF,initial,ACTOR,'new',include_initial_history=True)
        vaccine=[r for r in current['records'] if r['title']=='Vaccine']
        self.assertEqual({r['status'] for r in vaccine},{'historical_unverified','pending'})
        self.assertEqual(current['initial_history_version_id'],11)

class ResolutionRouteTests(unittest.TestCase):
    def setUp(self):
        self.f=existing.ActionCentreTest();self.f.setUp();self.addCleanup(self.f.tearDown)
        existing.extract(existing.APP/'main.py',['bmp_resolve_layer_activity'],self.f.api)
        self.f.assign(1,None)
    def centre(self,user=None,company=1,page=0):
        return self.f.api['bmp_action_centre'](company,user or self.f.admin,self.f.db,history_page=page)
    def record(self,status,user=None):
        return next(r for r in self.centre(user,page=1)['history' if status=='historical_unverified' else 'items'] if r['flock_id']==1 and r['kind']=='rearing' and r['display_status']==status)
    def resolve(self,r,action,user=None,confirmed=True):
        p=schemas.BMPActivityResolutionIn(activity_id=r['id'],expected_status=r['status'],expected_due_date=r['due_date'],action=action,reason='Documented reason',confirmed=confirmed)
        return self.f.api['bmp_resolve_layer_activity']('rearing',1,1,p,user or self.f.admin,self.f.db)
    def test_exemption_permissions_and_audit(self):
        r=self.record('due',self.f.farm);self.assertFalse(r['can_exempt']);self.assertTrue(self.record('due')['can_exempt'])
        for user in (self.f.farm,self.f.other):
            with self.assertRaises(HTTPException) as err:self.resolve(r,'exempt',user)
            self.assertEqual(err.exception.status_code,403);self.f.db.rollback()
        with self.assertRaises(HTTPException) as err:self.resolve(r,'exempt',confirmed=False)
        self.assertEqual(err.exception.status_code,409);self.f.db.rollback()
        self.resolve(r,'exempt')
        self.assertNotIn(r['id'],[i['id'] for i in self.centre()['items']])
        archived=next(i for i in self.centre(page=1)['history'] if i['id']==r['id'])
        self.assertEqual(archived['display_status'],'exempted');self.assertEqual(archived['resolution_history'][0]['approved_by']['user_id'],self.f.admin.id)
        self.assertEqual(archived['due_date'],r['due_date']);self.assertFalse(archived['can_complete_activity'])
        with self.assertRaises(HTTPException):self.resolve(r,'exempt')
        self.f.db.rollback()
        self.assertEqual(self.f.db.get(models.LayerRearingFlock,1).bmp_snapshot,self.f.snapshot)
    def test_historical_confirmation_permission_and_reopen(self):
        r=self.record('historical_unverified'); self.assertTrue(r['can_reconcile'])
        farm_record=self.record('historical_unverified',self.f.farm);self.assertFalse(farm_record['can_complete_activity']);self.assertFalse(farm_record['can_reconcile'])
        p=schemas.BMPActivityCompletionIn(activity_id=r['id'],actual_date=r['due_date'],comments='Archived evidence ref',confirmed=True,expected_status='historical_unverified',expected_due_date=r['due_date'])
        route=self.f.api['bmp_complete_layer']
        with self.assertRaises(HTTPException) as err:route('rearing',1,1,p,self.f.farm,self.f.db)
        self.assertEqual(err.exception.status_code,403);self.f.db.rollback()
        self.resolve(r,'reopen')
        live=next(i for i in self.centre()['items'] if i['id']==r['id']);self.assertEqual(live['display_status'],'overdue')
        with self.assertRaises(HTTPException) as err:route('rearing',1,1,p,self.f.admin,self.f.db)
        self.assertEqual(err.exception.status_code,409);self.f.db.rollback()
        self.assertEqual(live['due_date'],r['due_date'])
    def test_historical_confirmation_stored_and_separate(self):
        r=self.record('historical_unverified'); route=self.f.api['bmp_complete_layer']
        p=schemas.BMPActivityCompletionIn(activity_id=r['id'],actual_date=r['due_date'],comments='Archived evidence',confirmed=True,expected_status='historical_unverified',expected_due_date=r['due_date'])
        route('rearing',1,1,p,self.f.admin,self.f.db)
        h=next(i for i in self.centre(page=1)['history'] if i['id']==r['id'])
        self.assertEqual(h['display_status'],'completed');self.assertTrue(h['historical_resolution']);self.assertEqual(h['signed_by']['user_id'],self.f.admin.id)
        self.assertEqual(self.centre(self.f.farm,page=1)['historical_pending'],0)
        self.assertEqual(self.centre()['history'],[])
        self.assertNotIn(r['id'],[i['id'] for i in self.centre(self.f.glob,company=2,page=1)['history']])
        with self.assertRaises(HTTPException) as err:self.centre(self.f.farm,company=2,page=1)
        self.assertEqual(err.exception.status_code,403)
    def test_history_pagination_active_counts_unchanged(self):
        flock=self.f.db.get(models.LayerRearingFlock,1)
        state=copy.deepcopy(flock.bmp_activity_state)
        base=next(r for r in state['records'] if r['status']=='historical_unverified')
        state['records'].extend({**base,'id':f'history-{n}'} for n in range(105))
        flock.bmp_activity_state=state;self.f.db.commit()
        a=self.centre(self.f.farm,page=1);b=self.centre(self.f.farm,page=2)
        self.assertEqual(a['history_total'],106);self.assertEqual(a['historical_pending'],106)
        self.assertEqual(len(a['history']),100);self.assertEqual(len(b['history']),6)
        self.assertFalse({r['id'] for r in a['history']} & {r['id'] for r in b['history']})
        self.assertEqual(a['items'],b['items']);self.assertEqual(len(a['items']),2)

if __name__=='__main__':unittest.main()
