import pytest
from tests.test_harness import TAMPER_CASES, check_tamper, mocked_rows

@pytest.mark.parametrize("field,value,reason", TAMPER_CASES)
def test_tampered_frontier_rejected(tmp_path, field, value, reason):
    with pytest.raises(ValueError, match=reason):
        check_tamper(mocked_rows(tmp_path / "episode"), field, value)
