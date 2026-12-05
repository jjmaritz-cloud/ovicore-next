"""Generate operational records from immutable flock BMP snapshots.
Dates are biological age from hatch; range tasks are one completion window.
"""
from collections import Counter
from datetime import date, timedelta
from uuid import uuid4

MAX_ACTIVITIES = 5000


def activate(snapshot, hatch, today, previous, actor, timestamp, include_initial_history=False):
    if not snapshot or not hatch or hatch > today:
        raise ValueError('An assigned BMP and a valid hatch date are required')
    state = previous or {}
    if state.get('version_id') == snapshot['id']:
        return state
    records = [dict(r) for r in state.get('records', [])]
    for r in records:
        # Retain completed and already due activities; replace future activities only.
        if r['status'] == 'pending' and r['start_date'] > today.isoformat() and not r.get('deadline_extensions'):
            r.update(status='superseded', superseded_at=timestamp, superseded_by=actor)
    retained = [r for r in records if r['status'] != 'superseded']
    keys = {(r['category'], r['title'].strip().casefold(), r['start_date']) for r in retained}
    # A moved one-off can be matched only when its title/category is unique in
    # both the retained records and new programme. Exact date keys cover repeats.
    old_counts = Counter((r['category'], r['title'].strip().casefold()) for r in retained if r['schedule_type'] != 'recurring' and r['status'] not in ('historical_unverified', 'exempted') and not r.get('historical_resolution'))
    new_counts = Counter((t['category'], t['title'].strip().casefold()) for t in snapshot['tasks'] if t.get('schedule_type', 'once') != 'recurring' and t.get('requires_signoff', True))
    single_keys = {k for k, n in old_counts.items() if n == 1 and new_counts[k] == 1}
    for task in snapshot['tasks']:
        if not task.get('requires_signoff', True):
            continue
        mode = task.get('schedule_type', 'once')
        start = int(task['age_day'])
        end = int(task.get('end_age_day') if task.get('end_age_day') is not None else start)
        if not 0 <= start <= end <= 1500 or mode not in ('once','range','recurring'):
            raise ValueError('Invalid activity schedule')
        interval = int(task.get('interval_days') or 0) if mode == 'recurring' else 1
        if interval < 1:
            raise ValueError('Invalid activity interval')
        ages = range(start, end + 1, interval) if mode == 'recurring' else [start]
        title, category = task['title'], task['category']
        for age in ages:
            first = hatch + timedelta(days=age)
            due = hatch + timedelta(days=end if mode == 'range' else age)
            historical = due < today
            if historical and not (include_initial_history and not state.get('version_id')):
                continue
            key = (category, title.strip().casefold(), first.isoformat())
            if key in keys or (mode != 'recurring' and key[:2] in single_keys):
                continue
            if len(records) >= MAX_ACTIVITIES:
                raise ValueError('Activity history limit exceeded; review the programme schedule')
            records.append(dict(id=str(uuid4()), version_id=snapshot['id'], version=snapshot['version'],
                title=title, category=category, instructions=task.get('instructions',''),
                responsible=task.get('responsible','Farm Manager'), schedule_type=mode,
                reminder_policy=reminder_policy(task),
                start_date=first.isoformat(), due_date=due.isoformat(),
                status='historical_unverified' if historical else 'pending',
                **({'historical_origin': True, 'historical_cutoff': today.isoformat()} if historical else {}),
                generated_at=timestamp, generated_by=actor))
            keys.add(key)
    return {**state, 'version_id': snapshot['id'], 'activated_on': today.isoformat(),
            'activated_at': timestamp, 'activated_by': actor, 'records': records,
            **({'initial_history_version_id': snapshot['id'], 'initial_history_cutoff': today.isoformat(),
                'initial_history_hatch': hatch.isoformat()} if include_initial_history and not state.get('version_id') else {})}


def complete(state, activity_id, actual, today, actor, timestamp, comments):
    if not state or actual > today:
        raise ValueError('A valid actual completion date is required')
    records = [dict(r) for r in state['records']]
    record = next((r for r in records if r['id'] == activity_id), None)
    if record is None or record['status'] not in ('pending', 'historical_unverified'):
        raise ValueError('Activity cannot be completed; reload the register')
    if record['status'] == 'historical_unverified' and not comments.strip():
        raise ValueError('Historical completion requires supporting comments or evidence reference')
    if actual < date.fromisoformat(record['start_date']):
        raise ValueError('Completion date cannot precede the scheduled activity start')
    if record['status'] == 'historical_unverified':
        record['historical_resolution'] = {'action': 'confirmed_completed', 'reason': comments.strip(),
                                           'resolved_by': actor, 'resolved_at': timestamp}
    record.update(status='completed', actual_date=actual.isoformat(), signed_at=timestamp,
                  signed_by=actor, comments=comments)
    return {**state, 'records': records}


def reminder_policy(task):
    """Copy configuration from the assigned immutable version, not the latest BMP."""
    return {"enabled": task.get("reminder_enabled", False),
            "lead_days": task.get("reminder_lead_days", 0),
            "on_due": task.get("remind_on_due", True),
            "overdue": task.get("remind_overdue", False),
            "escalation_after_days": task.get("escalation_after_days"),
            "escalation_role": task.get("escalation_role")}


def resolve_policy(record, snapshot, history, hatch):
    """Legacy records: recover only an exact, unambiguous original-version match."""
    if "reminder_policy" in record:
        return record["reminder_policy"]
    if not hatch:
        return None
    versions = [snapshot] + [entry.get(key) for entry in (history or [])
                             for key in ("previous", "assigned")]
    version = next((v for v in versions if v and v.get("id") == record.get("version_id")), None)
    if not version:
        return None
    matches = []
    for task in version.get("tasks", []):
        if not task.get("requires_signoff", True):
            continue
        mode = task.get("schedule_type", "once")
        if (task.get("category"), task.get("title", "").strip().casefold(), mode) != (
                record.get("category"), record.get("title", "").strip().casefold(), record.get("schedule_type")):
            continue
        try:
            start = int(task["age_day"])
            end = int(task.get("end_age_day") if task.get("end_age_day") is not None else start)
            age = (date.fromisoformat(record["start_date"]) - hatch).days
            interval = int(task.get("interval_days") or 0)
            eligible = (start <= age <= end and interval > 0 and (age-start) % interval == 0) if mode == "recurring" else age == start
            due = hatch + timedelta(days=end if mode == "range" else age)
            if eligible and due.isoformat() == record.get("original_due_date", record["due_date"]):
                matches.append(reminder_policy(task))
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
    return matches[0] if len(matches) == 1 else None


def notification_state(record, policy, today):
    """One derived notification per task; no persistent duplicates or delivery claims.

    Advance notice is relative to window start; due notice is on window end.
    Escalation threshold counts calendar days after the due date.
    """
    result = {"reminder_status": "none", "escalation_due": False,
              "escalation_role": None, "escalation_due_date": None,
              "policy_resolved": policy is not None, "days_overdue": 0}
    if record["status"] != "pending":
        return result
    start = date.fromisoformat(record["start_date"])
    due = date.fromisoformat(record["due_date"])
    late = (today - due).days
    result["days_overdue"] = max(0, late)
    if not policy or not policy.get("enabled"):
        return result
    lead = policy.get("lead_days", 0)
    if isinstance(lead, int) and 0 < lead <= 365 and 0 < (start-today).days <= lead:
        result["reminder_status"] = "advance"
    elif today == due and policy.get("on_due"):
        result["reminder_status"] = "due"
    elif late > 0 and policy.get("overdue"):
        result["reminder_status"] = "overdue"
    threshold = policy.get("escalation_after_days")
    role = policy.get("escalation_role")
    if isinstance(threshold, int) and 1 <= threshold <= 365 and isinstance(role, str) and role.strip():
        result["escalation_role"] = role.strip()
        result["escalation_due_date"] = (due + timedelta(days=threshold)).isoformat()
        result["escalation_due"] = late >= threshold
    return result


def extend_deadline(state, activity_id, expected_due, revised_due, today, actor, timestamp, reason):
    """Approve a flock-specific deadline extension; never modify the BMP snapshot.

    Original start remains valid for completion; this is not a rescheduled start.
    Stale requests and repeated submissions must not overwrite another approval.
    """
    if not state or not reason.strip():
        raise ValueError('An existing activity and approval reason are required')
    records = [dict(r) for r in state['records']]
    record = next((r for r in records if r['id'] == activity_id), None)
    if record is None or record['status'] != 'pending':
        raise ValueError('Activity is not pending; reload the register')
    current_due = date.fromisoformat(record['due_date'])
    if current_due != expected_due:
        raise ValueError('Deadline changed; refresh activities before approving')
    if revised_due <= current_due or revised_due < today:
        raise ValueError('Revised deadline must be later than the existing deadline and not in the past')
    history = list(record.get('deadline_extensions', []))
    history.append(dict(previous_due_date=current_due.isoformat(), revised_due_date=revised_due.isoformat(),
                        reason=reason.strip(), approved_by=actor, approved_at=timestamp))
    record.update(original_due_date=record.get('original_due_date', record['due_date']),
                  due_date=revised_due.isoformat(), deadline_extensions=history)
    return {**state, 'records': records}


def backfill_initial_history(state, snapshot, hatch, assignment_history, actor, timestamp):
    """Recover omitted pre-activation occurrences only for an unambiguous initial version.

    Never turn a reconstructed task into an overdue notification without an explicit decision.
    A legacy multi-version history cannot establish the original activation cutoff reliably.
    """
    if not state or state.get('initial_history_version_id') or state.get('historical_review_required'):
        return state
    if (not hatch or state.get('version_id') != snapshot.get('id') or
            len(assignment_history or []) > 1 or any(r.get('version_id') != snapshot['id'] for r in state.get('records', [])) or
            any(entry.get('previous') or (entry.get('assigned') or {}).get('id') != snapshot['id'] for entry in (assignment_history or []))):
        return {**state, 'historical_review_required': True}
    try:
        cutoff = date.fromisoformat(state['activated_on'])
        candidates = activate(snapshot, hatch, cutoff, None, actor, timestamp, include_initial_history=True)
    except (ValueError, KeyError, TypeError, OverflowError):
        return {**state, 'historical_review_required': True}
    def key(r):
        return (r['category'], r['title'].strip().casefold(), r['start_date'],
                r.get('original_due_date', r['due_date']), r['schedule_type'])
    existing = {key(r) for r in state['records']}
    generated = {key(r) for r in candidates['records']}
    # Do not reconstruct from an amended hatch date or an inconsistent schedule.
    if not existing.issubset(generated):
        return {**state, 'historical_review_required': True}
    added = [r for r in candidates['records'] if r['status'] == 'historical_unverified' and key(r) not in existing]
    if len(state['records']) + len(added) > MAX_ACTIVITIES:
        return {**state, 'historical_review_required': True}
    return {**state, 'records': [*state['records'], *added],
            'initial_history_version_id': snapshot['id'], 'initial_history_cutoff': cutoff.isoformat(),
            'initial_history_hatch': hatch.isoformat()}


def resolve_activity(state, activity_id, expected_status, expected_due, action, actor, timestamp, reason):
    """Authorised exemption or return of a historical task to the live register."""
    if not state or not reason.strip():
        raise ValueError('An existing activity and approval reason are required')
    records = [dict(r) for r in state['records']]
    record = next((r for r in records if r['id'] == activity_id), None)
    if not record or record['status'] != expected_status or record['due_date'] != expected_due.isoformat():
        raise ValueError('Activity changed; refresh before approving')
    if action == 'exempt' and record['status'] in ('pending', 'historical_unverified'):
        next_status = 'exempted'
    elif action == 'reopen' and record['status'] == 'historical_unverified':
        next_status = 'pending'
    else:
        raise ValueError('Resolution is not permitted for this activity')
    event = {'action': action, 'previous_status': record['status'], 'new_status': next_status,
             'due_date': record['due_date'], 'reason': reason.strip(), 'approved_by': actor, 'approved_at': timestamp}
    record.update(status=next_status, resolution_history=[*record.get('resolution_history', []), event])
    return {**state, 'records': records}
