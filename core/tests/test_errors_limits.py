import pytest

from sv_core.errors import OUTPUT_TOO_LARGE, ActorError, internal_error
from sv_core.limits import Deadline, check_input_size, check_rows, human_bytes


def test_error_record_has_error_message_fix():
    err = ActorError("X", "msg", "do this", a=1)
    assert err.to_record() == {"error": "X", "message": "msg", "fix": "do this", "details": {"a": 1}}
    assert err.status_message().startswith("X: msg Fix: do this")
    assert len(ActorError("X", "m" * 2000, "f").status_message()) == 900


def test_internal_error_wraps():
    assert internal_error(ValueError("boom")).to_record()["error"] == "INTERNAL_ERROR"


def test_check_rows_includes_suggestion():
    with pytest.raises(ActorError) as ei:
        check_rows(11, 10, suggestion={"stride": {"lat": 2}})
    rec = ei.value.to_record()
    assert rec["error"] == OUTPUT_TOO_LARGE
    assert rec["details"] == {"estimatedRows": 11, "limitRows": 10, "suggestedInput": {"stride": {"lat": 2}}}
    check_rows(10, 10)


def test_check_input_size():
    check_input_size(None, 1)
    with pytest.raises(ActorError):
        check_input_size(2, 1)


def test_deadline():
    t = [0.0]
    d = Deadline(10, clock=lambda: t[0])
    d.check()
    t[0] = 11
    with pytest.raises(ActorError) as ei:
        d.check()
    assert ei.value.code == "TIMEOUT"


def test_human_bytes():
    assert human_bytes(500) == "500 B"
    assert human_bytes(2 * 1024**3) == "2.0 GB"
