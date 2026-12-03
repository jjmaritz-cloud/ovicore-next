"""Isolated regression checks for admin flock amendments.

Run using the backend environment (pytest). No database writes or live services.
"""
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from app import main, schemas


def flock(**changes):
    data = dict(id=1, company_id=2, flock_code="R-01", status="Draft",
                hatch_date=date(2026, 10, 1), placement_date=date(2026, 10, 2),
                planned_transfer_date=date(2027, 2, 1), birds_placed=30000,
                breed="ISA", farm_id=1, shed_id=2, actual_transfer_date=None,
                commercial_layer_flock=None, bmp_activity_state=None,
                notes="", last_saved_at=datetime(2026, 10, 2, 10))
    data.update(changes)
    return SimpleNamespace(**data)


def test_non_admin_cannot_patch_either_layer_register():
    user = SimpleNamespace(is_global_admin=False, is_company_admin=False)
    db = MagicMock()
    for method, schema in [(main.update_layer_rearing_flock, schemas.LayerRearingFlockPatch), (main.update_commercial_layer_flock, schemas.CommercialLayerFlockPatch)]:
        with pytest.raises(HTTPException) as exc:
            method(1, schema(amendment_reason="Correction", expected_last_saved_at=None, notes="Changed"), user, db)
        assert exc.value.status_code == 403
    db.query.assert_not_called()


def test_reason_and_stale_edit_rejected():
    f = flock()
    for reason, expected, code in [("  ", f.last_saved_at, 422), ("Correction", None, 409)]:
        with pytest.raises(HTTPException) as exc:
            main.validate_layer_flock_amendment(MagicMock(), f, "rearing", {"notes": "x"}, reason, expected)
        assert exc.value.status_code == code


def test_safe_date_correction_before_records():
    f = flock()
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    main.validate_layer_flock_amendment(db, f, "rearing", {"hatch_date": date(2026, 9, 30)}, "Date correction", f.last_saved_at)


def test_dates_blocked_with_history():
    f = flock(bmp_activity_state={"records": [{"status": "completed"}]})
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    with pytest.raises(HTTPException) as exc:
        main.validate_layer_flock_amendment(db, f, "rearing", {"hatch_date": date(2026, 9, 30)}, "Correction", f.last_saved_at)
    assert exc.value.status_code == 409


def test_audit_records_previous_new_and_actor():
    f = flock()
    db = MagicMock()
    user = SimpleNamespace(id=7, full_name="Admin")
    main.record_layer_flock_amendment(db, user, f, "rearing", {"hatch_date": date(2026, 9, 30), "notes": ""}, "  Correction  ")
    audit = db.add.call_args.args[0]
    assert audit.company_id == 2 and audit.admin_user_id == 7
    assert audit.reason == "Correction"
    assert audit.changes == {"hatch_date": {"previous": "2026-10-01", "new": "2026-09-30"}}


def test_invalid_date_and_count_rejected():
    f = flock()
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    for data in ({"hatch_date": date(2026, 10, 3)}, {"birds_placed": 0}):
        with pytest.raises(HTTPException) as exc:
            main.validate_layer_flock_amendment(db, f, "rearing", data, "Correction", f.last_saved_at)
        assert exc.value.status_code == 422
