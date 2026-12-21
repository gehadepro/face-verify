"""Rules engine: turns check results into an automated decision.

POC policy: nothing is approved automatically. Clean sessions go to manual review.
  any fail with severity "reject" -> reject   (expired document, under minimum age)
  any fail with severity "retry"  -> retry    (bad capture, unreadable / mistyped fields)
  otherwise                       -> manual_review
A reviewer can override any automated decision.
"""

from .checks import CheckResult

AUTO_APPROVE_ENABLED = False  # must stay False until the acceptance gates in the plan are met


def decide(results: list[CheckResult]) -> tuple[str, list[str]]:
    fails = [r for r in results if r.status == "fail"]
    reasons = [f"{r.name}: {r.reason}" for r in fails]
    reasons += [f"{r.name} (warning): {r.reason}" for r in results if r.status == "warn"]
    reasons += [f"{r.name} (not available): {r.reason}" for r in results if r.status == "not_available"]

    severities = {r.severity for r in fails}
    if "reject" in severities:
        return "reject", reasons
    if "retry" in severities:
        return "retry", reasons
    reasons.append("Automated approval is disabled in the POC: a reviewer must decide")
    return "manual_review", reasons


STATUS_FOR_DECISION = {"reject": "rejected", "retry": "retry", "manual_review": "pending_review"}
