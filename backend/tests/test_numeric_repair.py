from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.api.v1.repairs import _repair_value


@pytest.mark.parametrize("value", ["0", ".72", "-99999999.9999", " 0.8300 "])
def test_numeric_repair_preserves_precision(value):
    assert _repair_value("numeric_value", value) == Decimal(value)


@pytest.mark.parametrize("value", ["", "NaN", "Infinity", "100000000", "0.12345", "abc"])
def test_numeric_repair_rejects_invalid_decimal(value):
    with pytest.raises(HTTPException) as exc:
        _repair_value("numeric_value", value)
    assert exc.value.status_code == 422
