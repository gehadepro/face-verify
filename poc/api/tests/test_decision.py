from app.checks import CheckResult, failed, passed
from app.decision import AUTO_APPROVE_ENABLED, decide


def test_never_auto_verifies():
    assert AUTO_APPROVE_ENABLED is False
    decision, reasons = decide([passed("a"), CheckResult("face_similarity", "advisory", score=0.9)])
    assert decision == "manual_review"
    assert any("disabled" in r for r in reasons)


def test_reject_beats_retry():
    assert decide([failed("a", "retry", "x"), failed("b", "reject", "y")])[0] == "reject"


def test_retry():
    assert decide([failed("a", "retry", "x"), failed("b", "review", "y")])[0] == "retry"


def test_review_only_goes_to_manual_review():
    assert decide([failed("dup", "review", "x")])[0] == "manual_review"
