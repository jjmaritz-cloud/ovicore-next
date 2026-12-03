"""Test the actual layer master-record handlers without connecting to a database."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from app import main


@pytest.mark.parametrize("name,args", [
    ("create_layer_rearing_flock", [None]),
    ("create_layer_rearing_flock_new_row", [2]),
    ("create_commercial_layer_flock", [None]),
    ("create_commercial_layer_flock_new_row", [2]),
    ("transfer_layer_rearing_flock", [1, None]),
    ("delete_layer_rearing_flock", [1]),
    ("delete_commercial_layer_flock", [1]),
])
def test_farm_user_denied_before_database_access(name, args):
    user = SimpleNamespace(is_global_admin=False, is_company_admin=False, company_id=2)
    db = MagicMock()
    with pytest.raises(HTTPException) as exc:
        getattr(main, name)(*args, current_user=user, db=db)
    assert exc.value.status_code == 403
    assert not db.mock_calls
